"""Contract tests for the durable approval store and its registry seam.

These pin the behaviour an operator depends on, not the implementation:

* an approval exists only in durable storage and is spent exactly once;
* every binding field (action, parameters, requester, scope, expiry) must match;
* a missing or unavailable store refuses, it never silently falls back to memory;
* revocation and expiry are honoured by every later check.

Each test uses its own SQLite file under ``tmp_path``, so no test touches the
working tree or another test's approvals.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from core.ai_tool_permissions import (
    ApprovalRef,
    ApprovalInvocationContext,
    ApprovalStorageError,
    ToolPermission,
    ToolPermissionRegistry,
    ToolRisk,
)
from persistence.approval_store import ApprovalStorageUnavailable, DurableApprovalStore

pytestmark = pytest.mark.unit

ACTION = "paper.order"
PARAMS = {"symbol": "XAUUSD", "quantity": 1}
REQUESTER = "operator-1"
SCOPE = "account:paper"


class _Clock:
    """A settable clock, so expiry is exercised without sleeping."""

    def __init__(self, now: float = 1_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _store(tmp_path, clock: _Clock | None = None) -> DurableApprovalStore:
    return DurableApprovalStore(tmp_path / "approvals.sqlite3", clock=clock or _Clock())


def _issue(
    store: DurableApprovalStore, *, expires_at: float = 2_000.0, **overrides: Any
) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "ref": "ref-1",
        "action": ACTION,
        "parameters_hash": "a" * 64,
        "requester": REQUESTER,
        "scope": SCOPE,
        "binding_hash": "b" * 64,
        "expires_at": expires_at,
    }
    fields.update(overrides)
    store.issue(**fields)
    return fields


def _check(fields: dict, **overrides) -> dict:
    """The arguments a caller passes to is_active / consume for an issued record."""
    args = {k: v for k, v in fields.items() if k != "expires_at"}
    args.update(overrides)
    return args


# ── ApprovalRef and invocation context: every malformed field is refused ──────


@pytest.mark.parametrize(
    "override",
    [
        {"ref": ""},
        {"ref": "x" * 129},
        {"ref": 7},
        {"action": "  "},
        {"action": None},
        {"parameters_hash": "a" * 63},
        {"binding_hash": "B" * 64},
        {"binding_hash": "g" * 64},
        {"expires_at": True},
        {"expires_at": "soon"},
        {"expires_at": float("inf")},
        {"requester": "x" * 129},
        {"requester": " "},
        {"scope": ""},
        {"scope": "s" * 129},
    ],
)
def test_approval_ref_refuses_every_malformed_field(override) -> None:
    fields: dict[str, Any] = {
        "ref": "ref-1",
        "action": ACTION,
        "parameters_hash": "a" * 64,
        "requester": REQUESTER,
        "scope": SCOPE,
        "binding_hash": "b" * 64,
        "expires_at": 2_000.0,
    }
    fields.update(override)
    with pytest.raises(ValueError):
        ApprovalRef(**fields)


def test_invocation_context_refuses_blank_requester_or_scope() -> None:
    with pytest.raises(ValueError):
        ApprovalInvocationContext(requester=" ", scope=SCOPE, parameters_hash="a" * 64)
    with pytest.raises(ValueError):
        ApprovalInvocationContext(requester=REQUESTER, scope=" ", parameters_hash="a" * 64)


# ── Store construction ─────────────────────────────────────────────────────────


def test_store_refuses_a_blank_path() -> None:
    with pytest.raises(ValueError, match="path is required"):
        DurableApprovalStore("   ")


def test_store_refuses_process_local_memory() -> None:
    with pytest.raises(ValueError, match="durable"):
        DurableApprovalStore(":memory:")


def test_store_refuses_a_non_positive_timeout(tmp_path) -> None:
    with pytest.raises(ValueError, match="timeout must be positive"):
        DurableApprovalStore(tmp_path / "a.sqlite3", timeout_seconds=0)


def test_from_env_uses_the_configured_path(tmp_path, monkeypatch) -> None:
    target = tmp_path / "configured.sqlite3"
    monkeypatch.setenv("HOPEFX_APPROVAL_STORE_PATH", str(target))
    store = DurableApprovalStore.from_env(clock=_Clock())
    assert store.path == target
    assert "DurableApprovalStore" in repr(store)


def test_from_env_defaults_to_the_local_data_file(monkeypatch) -> None:
    monkeypatch.delenv("HOPEFX_APPROVAL_STORE_PATH", raising=False)
    store = DurableApprovalStore.from_env(clock=_Clock())
    assert store.path.as_posix().endswith("data/ai_approvals.sqlite3")


# ── Issue ──────────────────────────────────────────────────────────────────────


def test_issue_refuses_a_blank_scope(tmp_path) -> None:
    with pytest.raises(ValueError, match="scope is required"):
        _issue(_store(tmp_path), scope="  ")


def test_issue_refuses_an_expiry_that_is_not_in_the_future(tmp_path) -> None:
    with pytest.raises(ValueError, match="later than"):
        _issue(_store(tmp_path), expires_at=1_000.0)


def test_issue_refuses_a_non_finite_expiry(tmp_path) -> None:
    with pytest.raises(ValueError, match="finite"):
        _issue(_store(tmp_path), expires_at=float("nan"))


def test_issue_reports_a_broken_clock_as_storage_unavailable(tmp_path) -> None:
    def broken() -> float:
        raise RuntimeError("no time source")

    store = DurableApprovalStore(tmp_path / "a.sqlite3", clock=broken)
    with pytest.raises(ApprovalStorageUnavailable, match="clock"):
        _issue(store)


def test_issue_reports_a_nan_clock_as_storage_unavailable(tmp_path) -> None:
    store = DurableApprovalStore(tmp_path / "a.sqlite3", clock=lambda: float("nan"))
    with pytest.raises(ApprovalStorageUnavailable):
        _issue(store)


def test_an_unwritable_location_is_storage_unavailable_not_a_crash(tmp_path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("occupied", encoding="utf-8")
    store = DurableApprovalStore(blocker / "approvals.sqlite3", clock=_Clock())
    with pytest.raises(ApprovalStorageUnavailable):
        _issue(store)


# ── is_active: every binding field and the time window ────────────────────────


def test_an_issued_approval_is_active_for_its_exact_binding(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.is_active(**_check(fields), expires_at=fields["expires_at"]) is True


@pytest.mark.parametrize(
    "override",
    [
        {"action": "other.action"},
        {"parameters_hash": "c" * 64},
        {"requester": "someone-else"},
        {"scope": "account:other"},
        {"binding_hash": "c" * 64},
        {"scope": "  "},
    ],
)
def test_any_changed_binding_field_is_not_active(tmp_path, override) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.is_active(**_check(fields, **override)) is False


def test_an_unknown_ref_is_not_active(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.is_active(**_check(fields, ref="never-issued")) is False


def test_an_expired_approval_is_not_active(tmp_path) -> None:
    clock = _Clock(1_000.0)
    store = _store(tmp_path, clock)
    fields = _issue(store, expires_at=1_500.0)
    clock.now = 1_600.0
    assert store.is_active(**_check(fields)) is False


def test_a_supplied_now_is_checked_against_expiry(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store, expires_at=1_500.0)
    assert store.is_active(**_check(fields), now=1_400.0) is True
    assert store.is_active(**_check(fields), now=1_500.0) is False


def test_an_unparseable_now_fails_closed(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.is_active(**_check(fields), now=float("inf")) is False


def test_a_different_expiry_than_the_one_bound_is_not_active(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.is_active(**_check(fields), expires_at=fields["expires_at"] + 1) is False


def test_an_unparseable_expiry_argument_fails_closed(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.is_active(**_check(fields), expires_at=float("nan")) is False


def test_a_corrupt_stored_expiry_fails_closed(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE ai_approval_records SET expires_at = 'not-a-time' WHERE ref = ?", (fields["ref"],))
    assert store.is_active(**_check(fields)) is False


# ── consume: one use, exact binding, no replay ────────────────────────────────


def test_consume_succeeds_exactly_once(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.consume(**_check(fields)) is True
    assert store.consume(**_check(fields)) is False


def test_a_consumed_approval_is_no_longer_active(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    store.consume(**_check(fields))
    assert store.is_active(**_check(fields)) is False


@pytest.mark.parametrize("override", [{"action": "other.action"}, {"requester": "mallory"}, {"scope": "account:x"}])
def test_consume_refuses_a_mismatched_binding_and_leaves_the_approval_usable(tmp_path, override) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.consume(**_check(fields, **override)) is False
    assert store.consume(**_check(fields)) is True


def test_consume_refuses_an_expired_approval(tmp_path) -> None:
    clock = _Clock(1_000.0)
    store = _store(tmp_path, clock)
    fields = _issue(store, expires_at=1_500.0)
    clock.now = 1_600.0
    assert store.consume(**_check(fields)) is False


def test_consume_fails_closed_on_an_unparseable_now_or_blank_scope(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.consume(**_check(fields), now=float("nan")) is False
    assert store.consume(**_check(fields, scope="  ")) is False
    assert store.consume(**_check(fields)) is True


def test_consume_refuses_a_different_expiry_than_the_one_bound(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.consume(**_check(fields), expires_at=fields["expires_at"] + 5) is False


def test_consume_with_a_corrupt_stored_expiry_refuses_and_does_not_spend(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE ai_approval_records SET expires_at = 'x' WHERE ref = ?", (fields["ref"],))
    assert store.consume(**_check(fields)) is False
    with sqlite3.connect(store.path) as connection:
        consumed = connection.execute("SELECT consumed_at FROM ai_approval_records WHERE ref = ?", (fields["ref"],))
        assert consumed.fetchone()[0] is None


# ── revoke ─────────────────────────────────────────────────────────────────────


def test_revoke_makes_an_approval_inactive_and_cannot_be_repeated(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    assert store.revoke(fields["ref"], revoked_by="owner") is True
    assert store.is_active(**_check(fields)) is False
    assert store.revoke(fields["ref"], revoked_by="owner") is False


def test_a_revoked_approval_cannot_be_consumed(tmp_path) -> None:
    store = _store(tmp_path)
    fields = _issue(store)
    store.revoke(fields["ref"], revoked_by="owner")
    assert store.consume(**_check(fields)) is False


def test_revoke_requires_a_named_revoker(tmp_path) -> None:
    with pytest.raises(ValueError, match="revoked_by"):
        _store(tmp_path).revoke("ref-1", revoked_by="  ")


def test_revoke_refuses_a_non_finite_time(tmp_path) -> None:
    with pytest.raises(ValueError, match="finite"):
        _store(tmp_path).revoke("ref-1", revoked_by="owner", now=float("inf"))


def test_a_revoke_on_an_unwritable_store_is_storage_unavailable(tmp_path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(ApprovalStorageUnavailable):
        DurableApprovalStore(blocker / "a.sqlite3", clock=_Clock()).revoke("ref", revoked_by="owner")


# ── Schema migration: an older database gains the consumption column ─────────


def test_an_older_database_without_consumed_at_is_migrated_in_place(tmp_path) -> None:
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE ai_approval_records (
                ref TEXT PRIMARY KEY, action TEXT NOT NULL, parameters_hash TEXT NOT NULL,
                requester TEXT NOT NULL, scope TEXT NOT NULL, binding_hash TEXT NOT NULL,
                created_at REAL NOT NULL, expires_at REAL NOT NULL,
                revoked_at REAL, revoked_by TEXT
            )
            """
        )
        connection.execute(
            "INSERT INTO ai_approval_records VALUES ('old', ?, ?, ?, ?, ?, 1000, 2000, NULL, NULL)",
            (ACTION, "a" * 64, REQUESTER, SCOPE, "b" * 64),
        )
    store = DurableApprovalStore(path, clock=_Clock())
    assert (
        store.consume(
            ref="old",
            action=ACTION,
            parameters_hash="a" * 64,
            requester=REQUESTER,
            scope=SCOPE,
            binding_hash="b" * 64,
        )
        is True
    )
    with sqlite3.connect(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(ai_approval_records)")}
    assert "consumed_at" in columns


# ── Registry seam: no store means no approval, ever ───────────────────────────


def _registry(store=None) -> ToolPermissionRegistry:
    return ToolPermissionRegistry(
        [ToolPermission(ACTION, "1.0.0", ToolRisk.PAPER_TRADING, requires_approval=True)],
        version="contract-test",
        approval_store=store,
    )


def test_a_registry_without_a_store_cannot_issue_an_approval() -> None:
    with pytest.raises(ApprovalStorageError, match="fail closed"):
        _registry().issue_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE)


def test_a_registry_without_a_store_refuses_verify_and_consume() -> None:
    registry = _registry()
    ref = ApprovalRef(
        ref="ref-x",
        action=ACTION,
        parameters_hash="a" * 64,
        requester=REQUESTER,
        scope=SCOPE,
        binding_hash="b" * 64,
        expires_at=2_000.0,
    )
    assert registry.verify_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE, approval=ref) is False
    assert registry.consume_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE, approval=ref) is False


def test_revoking_through_a_registry_without_a_store_reports_false_not_success() -> None:
    assert _registry().revoke_approval("anything", revoked_by="owner") is False


def test_a_registry_with_a_store_round_trips_a_real_approval(tmp_path) -> None:
    registry = _registry(_store(tmp_path))
    ref = registry.issue_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE)
    assert registry.verify_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE, approval=ref) is True
    assert registry.consume_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE, approval=ref) is True
    assert registry.consume_approval(ACTION, parameters=PARAMS, requester=REQUESTER, scope=SCOPE, approval=ref) is False
