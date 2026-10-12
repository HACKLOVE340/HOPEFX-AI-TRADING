from __future__ import annotations

import multiprocessing
import sqlite3
import time
from pathlib import Path

import pytest

from core.ai_tool_permissions import ApprovalRef, ToolPermission, ToolPermissionRegistry, ToolRisk
from persistence.approval_store import ApprovalStorageUnavailable, DurableApprovalStore


def _registry(path: Path, now: list[float] | None = None) -> ToolPermissionRegistry:
    clock = (lambda: now[0]) if now is not None else None
    store = DurableApprovalStore(path, clock=clock or time.time)
    kwargs = {"approval_store": store}
    if clock is not None:
        kwargs["clock"] = clock
    return ToolPermissionRegistry(
        [ToolPermission("live.order", "1.0.0", ToolRisk.LIVE_TRADING)],
        version="permissions-test",
        **kwargs,
    )


def _verify_after_restart(path_string: str, approval: ApprovalRef, result_queue: object) -> None:
    registry = _registry(Path(path_string))
    result = registry.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )
    result_queue.put(result)


def test_approval_survives_registry_restart(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    first = _registry(path)
    approval = first.issue_approval(
        "live.order",
        parameters={"symbol": "XAUUSD", "quantity": 1},
        requester="operator-1",
        scope="account:paper",
    )

    second = _registry(path)
    assert second.review(
        "live.order",
        approved=approval,
        parameters={"symbol": "XAUUSD", "quantity": 1},
        requester="operator-1",
        scope="account:paper",
        live_mode=True,
    ).allowed


def test_expired_approval_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    now = [100.0]
    registry = _registry(path, now)
    approval = registry.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
    )
    now[0] = approval.expires_at

    assert not registry.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )


def test_revocation_survives_registry_restart(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    first = _registry(path)
    approval = first.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
    )
    assert first.revoke_approval(approval.ref, revoked_by="superadmin")

    second = _registry(path)
    assert not second.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )


def test_approval_storage_is_bound_to_exact_request(tmp_path: Path) -> None:
    registry = _registry(tmp_path / "approvals.sqlite3")
    approval = registry.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD", "quantity": 1}, requester="operator-1", scope="account:paper"
    )
    for parameters, requester, scope in (
        ({"symbol": "XAUUSD", "quantity": 2}, "operator-1", "account:paper"),
        ({"symbol": "XAUUSD", "quantity": 1}, "operator-2", "account:paper"),
        ({"symbol": "XAUUSD", "quantity": 1}, "operator-1", "account:other"),
    ):
        assert not registry.verify_approval(
            "live.order", parameters=parameters, requester=requester, scope=scope, approval=approval
        )


def test_unavailable_storage_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "not_a_database"
    path.mkdir()
    registry = _registry(path)
    approval = ApprovalRef(
        ref="x",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="0" * 64,
        expires_at=9999999999.0,
    )
    assert not registry.verify_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper", approval=approval
    )
    with pytest.raises(ApprovalStorageUnavailable):
        registry.issue_approval(
            "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
        )


def test_two_processes_can_read_the_same_record(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    first = _registry(path)
    approval = first.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
    )
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue()
    process = context.Process(target=_verify_after_restart, args=(str(path), approval, result_queue))
    process.start()
    process.join(timeout=10)
    assert process.exitcode == 0
    assert result_queue.get(timeout=2) is True


def test_schema_contains_revocation_and_expiry_columns(tmp_path: Path) -> None:
    store = DurableApprovalStore(tmp_path / "approvals.sqlite3")
    store.issue(
        ref="ref",
        action="live.order",
        parameters_hash="0" * 64,
        requester="op",
        scope="s",
        binding_hash="1" * 64,
        expires_at=4_102_444_800.0,
    )
    with sqlite3.connect(tmp_path / "approvals.sqlite3") as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(ai_approval_records)")}
    assert {"expires_at", "revoked_at", "revoked_by"} <= columns


def test_corrupt_persisted_expiry_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    registry = _registry(path)
    approval = registry.issue_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
    )
    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE ai_approval_records SET expires_at = ? WHERE ref = ?",
            ("not-a-timestamp", approval.ref),
        )
        connection.commit()

    assert not registry.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )


@pytest.mark.parametrize("check_at", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_verification_clock_fails_closed(tmp_path: Path, check_at: float) -> None:
    store = DurableApprovalStore(tmp_path / "approvals.sqlite3", clock=lambda: 100.0)
    store.issue(
        ref="finite-clock-test",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="1" * 64,
        expires_at=200.0,
    )

    assert not store.is_active(
        ref="finite-clock-test",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="1" * 64,
        now=check_at,
    )


@pytest.mark.parametrize("clock_value", [float("nan"), float("inf"), float("-inf")])
def test_issue_refuses_nonfinite_store_clock_before_creating_database(tmp_path: Path, clock_value: float) -> None:
    path = tmp_path / "bad-clock.sqlite3"
    store = DurableApprovalStore(path, clock=lambda: clock_value)

    with pytest.raises(ApprovalStorageUnavailable, match="clock"):
        store.issue(
            ref="bad-clock",
            action="live.order",
            parameters_hash="0" * 64,
            requester="operator-1",
            scope="account:paper",
            binding_hash="1" * 64,
            expires_at=200.0,
        )

    assert not path.exists(), "invalid created_at must be rejected before any durable write"


@pytest.mark.parametrize("expires_at", [float("nan"), float("inf"), float("-inf"), 99.0, "invalid"])
def test_issue_refuses_invalid_or_past_expiry_before_creating_database(tmp_path: Path, expires_at: object) -> None:
    path = tmp_path / "bad-expiry.sqlite3"
    store = DurableApprovalStore(path, clock=lambda: 100.0)

    with pytest.raises(ValueError, match="expires_at"):
        store.issue(
            ref="bad-expiry",
            action="live.order",
            parameters_hash="0" * 64,
            requester="operator-1",
            scope="account:paper",
            binding_hash="1" * 64,
            expires_at=expires_at,
        )

    assert not path.exists(), "invalid expiry must be rejected before any durable write"


@pytest.mark.parametrize("revoked_at", [float("nan"), float("inf"), float("-inf"), "invalid"])
def test_revoke_refuses_invalid_explicit_timestamp_without_revoking(tmp_path: Path, revoked_at: object) -> None:
    path = tmp_path / "bad-revocation.sqlite3"
    store = DurableApprovalStore(path, clock=lambda: 100.0)
    store.issue(
        ref="revocation-clock",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="1" * 64,
        expires_at=200.0,
    )

    with pytest.raises(ValueError, match="now"):
        store.revoke("revocation-clock", revoked_by="superadmin", now=revoked_at)

    assert store.is_active(
        ref="revocation-clock",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="1" * 64,
        now=150.0,
    )


def test_revoke_refuses_nonfinite_store_clock_without_revoking(tmp_path: Path) -> None:
    path = tmp_path / "bad-revoke-clock.sqlite3"
    valid_store = DurableApprovalStore(path, clock=lambda: 100.0)
    valid_store.issue(
        ref="bad-revoke-clock",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="1" * 64,
        expires_at=200.0,
    )
    invalid_clock_store = DurableApprovalStore(path, clock=lambda: float("inf"))

    with pytest.raises(ApprovalStorageUnavailable, match="clock"):
        invalid_clock_store.revoke("bad-revoke-clock", revoked_by="superadmin")

    assert valid_store.is_active(
        ref="bad-revoke-clock",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="1" * 64,
        now=150.0,
    )


def test_consumption_is_single_use_and_survives_store_restart(tmp_path: Path) -> None:
    path = tmp_path / "single-use.sqlite3"
    record = {
        "ref": "single-use",
        "action": "live.order",
        "parameters_hash": "0" * 64,
        "requester": "operator-1",
        "scope": "account:paper",
        "binding_hash": "1" * 64,
    }
    store = DurableApprovalStore(path, clock=lambda: 100.0)
    store.issue(**record, expires_at=200.0)

    assert store.consume(**record, now=150.0) is True

    restarted = DurableApprovalStore(path, clock=lambda: 150.0)
    assert restarted.is_active(**record, now=150.0) is False
    assert restarted.consume(**record, now=150.0) is False


def _consume_at_barrier(path_string: str, record: dict[str, str], ready: object, start: object, results: object) -> None:
    store = DurableApprovalStore(Path(path_string))
    ready.put(True)
    start.wait(timeout=10)
    results.put(store.consume(**record))


def test_two_workers_cannot_consume_the_same_approval(tmp_path: Path) -> None:
    path = tmp_path / "concurrent-single-use.sqlite3"
    record = {
        "ref": "concurrent-single-use",
        "action": "live.order",
        "parameters_hash": "0" * 64,
        "requester": "operator-1",
        "scope": "account:paper",
        "binding_hash": "1" * 64,
    }
    store = DurableApprovalStore(path)
    store.issue(**record, expires_at=time.time() + 300.0)

    context = multiprocessing.get_context("spawn")
    ready = context.Queue()
    start = context.Event()
    results = context.Queue()
    processes = [
        context.Process(target=_consume_at_barrier, args=(str(path), record, ready, start, results))
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    assert ready.get(timeout=10) is True
    assert ready.get(timeout=10) is True
    start.set()
    outcomes = [results.get(timeout=10), results.get(timeout=10)]
    for process in processes:
        process.join(timeout=10)
        assert process.exitcode == 0

    assert sorted(outcomes) == [False, True]


def test_legacy_approval_database_migrates_without_invalidating_active_rows(tmp_path: Path) -> None:
    path = tmp_path / "legacy-approvals.sqlite3"
    record = {
        "ref": "legacy-active",
        "action": "live.order",
        "parameters_hash": "0" * 64,
        "requester": "operator-1",
        "scope": "account:paper",
        "binding_hash": "1" * 64,
    }
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE ai_approval_records (
                ref TEXT PRIMARY KEY,
                action TEXT NOT NULL,
                parameters_hash TEXT NOT NULL,
                requester TEXT NOT NULL,
                scope TEXT NOT NULL,
                binding_hash TEXT NOT NULL,
                expires_at REAL NOT NULL,
                revoked_at REAL,
                revoked_by TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO ai_approval_records
                (ref, action, parameters_hash, requester, scope, binding_hash, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (*record.values(), 200.0),
        )

    store = DurableApprovalStore(path, clock=lambda: 150.0)
    assert store.is_active(**record, now=150.0) is True
    with sqlite3.connect(path) as connection:
        assert "consumed_at" in {row[1] for row in connection.execute("PRAGMA table_info(ai_approval_records)")}
    assert store.consume(**record, now=150.0) is True
