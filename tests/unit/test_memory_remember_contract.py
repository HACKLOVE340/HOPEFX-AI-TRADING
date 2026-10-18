"""Contract tests for ``ai.memory.tiers.remember`` and its durable-backend seam.

Every entry carries provenance (tenant, scope, version, content digest), and a
caller that requires durability is refused rather than told a volatile write
succeeded. These tests pin that contract for each tier outcome.
"""

from __future__ import annotations

import pytest

from ai.memory import tiers
from ai.memory.provenance import content_digest

pytestmark = pytest.mark.unit


class _Backend:
    """A durable-backend double. A row is durable only once its write is acknowledged."""

    def __init__(self, outcome):
        self.outcome = outcome
        self.attempts: list[dict] = []
        self.stored: list[dict] = []

    def write_entry(self, entry):
        self.attempts.append(entry)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        if self.outcome is True:
            self.stored.append(entry)
        return self.outcome

    def read_entries(self, *, operator, tier, kind=None, limit):
        return [e for e in self.stored if e["operator"] == operator and e["tier"] == tier][:limit]


@pytest.fixture(autouse=True)
def _clean_memory():
    tiers.reset_for_testing()
    tiers.set_backend(None)
    yield
    tiers.set_backend(None)
    tiers.reset_for_testing()


def _remember(**overrides):
    fields = {
        "operator": "operator-a",
        "kind": "observation",
        "value": {"mode": "paper"},
        "source": "test-fixture",
    }
    fields.update(overrides)
    tier = fields.pop("tier", "episodic")
    return tiers.remember(tier, **fields)


# ── Provenance on every entry ─────────────────────────────────────────────────


def test_defaults_bind_the_entry_to_its_operator_and_tier_scope() -> None:
    entry = _remember()
    assert entry["tenant_id"] == "operator-a"
    assert entry["scope"] == "episodic:operator"
    assert entry["version"] == "memory-v1"
    assert entry["digest"] == content_digest({"mode": "paper"})


def test_a_session_scope_defaults_to_the_session() -> None:
    entry = _remember(tier="session", session_id="s-1")
    assert entry["scope"] == "session:s-1"
    assert entry["session_id"] == "s-1"


def test_explicit_tenant_scope_and_version_are_stored_as_given() -> None:
    entry = _remember(tenant_id="tenant-7", scope="project:p-9", version="memory-v2")
    assert entry["tenant_id"] == "tenant-7"
    assert entry["scope"] == "project:p-9"
    assert entry["version"] == "memory-v2"


@pytest.mark.parametrize(
    "override",
    [
        {"tenant_id": "   "},
        {"scope": ""},
        {"version": "  "},
        {"session_id": " "},
        {"operator": " "},
        {"kind": ""},
        {"source": "   "},
    ],
)
def test_each_blank_provenance_field_is_refused(override) -> None:
    with pytest.raises(ValueError):
        _remember(**override)


def test_an_unknown_tier_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown tier"):
        _remember(tier="scratchpad")


def test_a_value_that_cannot_be_serialised_is_refused() -> None:
    circular: dict = {}
    circular["self"] = circular
    with pytest.raises(ValueError):
        _remember(value=circular)


def test_the_long_term_tier_is_only_reachable_through_governance() -> None:
    with pytest.raises(PermissionError, match="governance"):
        _remember(tier="long_term")


# ── Durable backend: each acknowledgement outcome ─────────────────────────────


def test_an_acknowledged_write_is_reported_durable() -> None:
    backend = _Backend(True)
    tiers.set_backend(backend)
    entry = _remember(require_durable=True)
    assert backend.stored and backend.stored[0]["id"] == entry["id"]
    assert tiers.backend_is_durable() is True


def test_a_required_write_with_no_backend_is_refused() -> None:
    with pytest.raises(tiers.MemoryPersistenceUnavailable, match="no durable backend"):
        _remember(require_durable=True)


def test_a_required_write_that_raises_is_refused_and_not_kept_in_memory() -> None:
    tiers.set_backend(_Backend(RuntimeError("disk full")))
    with pytest.raises(tiers.MemoryPersistenceUnavailable, match="write failed"):
        _remember(require_durable=True)
    assert tiers.recall("episodic", operator="operator-a") == []


def test_a_required_write_that_is_not_acknowledged_is_refused() -> None:
    tiers.set_backend(_Backend(False))
    with pytest.raises(tiers.MemoryPersistenceUnavailable, match="not acknowledged"):
        _remember(require_durable=True)


def test_an_optional_write_that_raises_returns_the_entry_but_is_not_shown_as_durable() -> None:
    backend = _Backend(RuntimeError("network down"))
    tiers.set_backend(backend)
    entry = _remember()
    assert entry["value"] == {"mode": "paper"}
    # Recall reads the durable store as authoritative, so an unacknowledged
    # write must not appear there as though it had been retained.
    assert tiers.recall("episodic", operator="operator-a") == []
    assert backend.attempts


def test_an_optional_write_that_is_not_acknowledged_is_not_shown_as_durable() -> None:
    backend = _Backend(False)
    tiers.set_backend(backend)
    _remember()
    assert tiers.recall("episodic", operator="operator-a") == []


def test_an_acknowledged_optional_write_is_recalled_from_the_durable_store() -> None:
    backend = _Backend(True)
    tiers.set_backend(backend)
    _remember()
    rows = tiers.recall("episodic", operator="operator-a")
    assert len(rows) == 1 and rows[0]["value"] == {"mode": "paper"}


def test_the_working_tier_is_never_sent_to_the_durable_backend() -> None:
    backend = _Backend(True)
    tiers.set_backend(backend)
    _remember(tier="working")
    assert backend.attempts == []
    with pytest.raises(tiers.MemoryPersistenceUnavailable):
        _remember(tier="working", require_durable=True)


def test_a_backend_can_be_removed_and_the_process_reports_it_volatile() -> None:
    tiers.set_backend(_Backend(True))
    tiers.set_backend(None)
    assert tiers.current_backend() is None
    assert tiers.backend_is_durable() is False
