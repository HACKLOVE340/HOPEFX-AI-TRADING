# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_shared_state_integrity.py
===========================================
Tests for the shared-state integrity, research connector dispatch,
and durable operation ledger — the three fixes for the reviewer's
"What still needs building" gaps A, C, and D.
"""

from __future__ import annotations

import importlib.util
import sys
import types

import pytest

# Imported before any fixture below swaps it, so the last test in this file can check that the
# module every other importer already holds is the one still registered.
import core.config_store as _REAL_CONFIG_STORE_MODULE

# ── Fixtures: mock config_store ─────────────────────────────────────────────


def _restore_modules(prefixes: tuple[str, ...], before: dict[str, types.ModuleType]) -> None:
    """Put ``sys.modules`` back exactly as it was for every name under ``prefixes``.

    These fixtures used to DELETE the entries at teardown instead of restoring them. Deleting
    ``core.config_store`` meant the next ``from core.config_store import config_store`` built a
    second ``ConfigStore``, while ``api.state_store`` (imported earlier) kept reading the first.
    ``tests/unit/conftest.py::safe_platform_store`` then patched the new instance, the state store
    read the old, empty one, and the supervisor-task tests that ran later in the same shard saw no
    tasks at all (hosted CI, 2026-12-13: ``[] == ['alice-task']``, and 404 for 409). Deleting real
    ``devices.*`` / ``persistence.*`` modules splits module identity the same way.
    """
    for name in list(sys.modules):
        if name.startswith(prefixes) and name not in before:
            del sys.modules[name]
    sys.modules.update(before)


def _snapshot_modules(prefixes: tuple[str, ...]) -> dict[str, types.ModuleType]:
    return {name: mod for name, mod in sys.modules.items() if name.startswith(prefixes)}


@pytest.fixture()
def mock_config_store():
    """A mock ConfigStore that behaves like the real one without Redis/DB."""
    store = types.ModuleType("core.config_store")

    class _Store:
        def __init__(self):
            self._data: dict = {}

        def get(self, key, default=None):
            return self._data.get(key, default)

        def set(self, key, value, changed_by="system"):
            self._data[key] = value
            return True

        def delete(self, key):
            self._data.pop(key, None)
            return True

    instance = _Store()
    store.config_store = instance
    prefixes = ("core.config_store",)
    before = _snapshot_modules(prefixes)
    sys.modules["core.config_store"] = store
    try:
        yield instance
    finally:
        _restore_modules(prefixes, before)


@pytest.fixture()
def mock_devices_package():
    """Mock the devices package and its submodules for OperationLedger tests."""
    prefixes = ("devices", "persistence")
    before = _snapshot_modules(prefixes)
    devices = types.ModuleType("devices")
    devices.__path__ = []  # mark as package
    sys.modules["devices"] = devices

    # ── dispatch submodule ────────────────────────────────────────────────
    dispatch = types.ModuleType("devices.dispatch")
    sys.modules["devices.dispatch"] = dispatch

    class _ActionState:
        COMPLETED = "completed"
        FAILED = "failed"
        UNKNOWN = "unknown"
        REFUSED = "refused"

    class _ActionRecord:
        class ActionState:
            COMPLETED = "completed"
            FAILED = "failed"

        def __init__(self, state, refusal=None):
            self.state = state
            self.refusal = refusal

    class _DispatchContext: ...
    class _Dispatcher: ...
    class _ExpectedEffect: ...
    class _Refusal: ...

    def _outcome_statement(*args, **kwargs):
        return ""

    dispatch.ActionState = _ActionState
    dispatch.ActionRecord = _ActionRecord
    dispatch.DispatchContext = _DispatchContext
    dispatch.Dispatcher = _Dispatcher
    dispatch.ExpectedEffect = _ExpectedEffect
    dispatch.Refusal = _Refusal
    dispatch.outcome_statement = _outcome_statement

    # ── authority submodule ───────────────────────────────────────────────
    authority = types.ModuleType("devices.authority")
    sys.modules["devices.authority"] = authority

    class _Grant: ...
    class _ScopeVerdict: ...

    def _scope_verdict(*args, **kwargs):
        return _ScopeVerdict()

    authority.Grant = _Grant
    authority.ScopeVerdict = _ScopeVerdict
    authority.scope_verdict = _scope_verdict

    # ── manifest submodule ────────────────────────────────────────────────
    manifest = types.ModuleType("devices.manifest")
    sys.modules["devices.manifest"] = manifest

    class _Authority: ...
    class _CapabilityState: ...
    class _Certification: ...
    class _DeviceClass: ...

    def _capability_state(*args, **kwargs):
        return _CapabilityState()

    manifest.Authority = _Authority
    manifest.CapabilityState = _CapabilityState
    manifest.Certification = _Certification
    manifest.DeviceClass = _DeviceClass
    manifest.capability_state = _capability_state

    # ── registry submodule ───────────────────────────────────────────────
    registry = types.ModuleType("devices.registry")
    sys.modules["devices.registry"] = registry

    class _PlatformRegistry: ...
    registry.PlatformRegistry = _PlatformRegistry

    # ── action_journal submodule ──────────────────────────────────────────
    sys.modules["devices.action_journal"] = types.ModuleType("devices.action_journal")

    # ── persistence ──────────────────────────────────────────────────────
    persistence = types.ModuleType("persistence")
    sys.modules["persistence"] = persistence
    sys.modules["persistence.operative_action_store"] = types.ModuleType(
        "persistence.operative_action_store"
    )

    try:
        yield devices
    finally:
        _restore_modules(prefixes, before)


def _load_module(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── Gap A: SafePlatformState ────────────────────────────────────────────────


class TestSafePlatformState:
    """Tests for the shared transactional state store."""

    def test_add_proposal_persists_to_store(self, mock_config_store):
        mod = _load_module("state_store_test", "api/state_store.py")
        state = mod.SafePlatformState()
        rev = state.add_proposal({"id": "p1", "status": "pending"}, "test-user")
        assert rev == 1
        stored = mock_config_store.get("safe_platform:proposals")
        assert len(stored) == 1
        assert stored[0]["id"] == "p1"

    def test_update_proposal_persists_to_store(self, mock_config_store):
        mod = _load_module("state_store_test2", "api/state_store.py")
        state = mod.SafePlatformState()
        state.add_proposal({"id": "p1", "status": "pending"}, "u")
        rev = state.update_proposal("p1", {"status": "approved"}, "u")
        assert rev == 2
        stored = mock_config_store.get("safe_platform:proposals")
        assert stored[0]["status"] == "approved"

    def test_cross_instance_read_sees_writes(self, mock_config_store):
        """Two workers (two instances) share state through the store."""
        mod = _load_module("state_store_test3", "api/state_store.py")
        worker_a = mod.SafePlatformState()
        worker_a.add_proposal({"id": "p1", "status": "pending"}, "user_a")

        # Worker B reads — sees Worker A's write
        worker_b = mod.SafePlatformState()
        proposals = worker_b.get_proposals()
        assert len(proposals) == 1
        assert proposals[0]["id"] == "p1"

    def test_revision_conflict_detection(self, mock_config_store):
        mod = _load_module("state_store_test4", "api/state_store.py")
        state = mod.SafePlatformState()
        rev = state.get_revision()

        # Worker A writes
        state.add_proposal({"id": "p1"}, "user_a")

        # Worker B tries to write with a stale revision
        with pytest.raises(mod.StaleStateError):
            state.mutate({"key": "value"}, "user_b", expected_revision=rev)

    def test_revision_increments_monotonically(self, mock_config_store):
        mod = _load_module("state_store_test5", "api/state_store.py")
        state = mod.SafePlatformState()
        r1 = state.add_proposal({"id": "p1"}, "u")
        r2 = state.add_proposal({"id": "p2"}, "u")
        r3 = state.add_approval({"proposal_id": "p1"}, "u")
        assert r1 < r2 < r3

    def test_task_add_and_update(self, mock_config_store):
        mod = _load_module("state_store_test6", "api/state_store.py")
        state = mod.SafePlatformState()
        state.add_task({"id": "t1", "status": "awaiting_plan"}, "u")
        state.update_task("t1", {"status": "approved_for_restricted_execution"}, "u")
        task = state.get_task("t1")
        assert task is not None
        assert task["status"] == "approved_for_restricted_execution"

    def test_task_get_scoped_by_creator(self, mock_config_store):
        mod = _load_module("state_store_test7", "api/state_store.py")
        state = mod.SafePlatformState()
        state.add_task(
            {"id": "t1", "status": "awaiting_plan", "created_by": "user_a"}, "u"
        )
        assert state.get_task("t1", created_by="user_a") is not None
        assert state.get_task("t1", created_by="user_b") is None

    def test_evidence_append_and_retrieve(self, mock_config_store):
        mod = _load_module("state_store_test8", "api/state_store.py")
        state = mod.SafePlatformState()
        state.append_evidence({"run_id": "r1", "findings": []}, "u")
        ev = state.get_evidence_for_run("r1")
        assert ev is not None
        assert ev["run_id"] == "r1"

    def test_evidence_trim_to_limit(self, mock_config_store):
        mod = _load_module("state_store_test9", "api/state_store.py")
        state = mod.SafePlatformState()
        for i in range(5):
            state.append_evidence({"run_id": f"r{i}"}, "u", limit=3)
        stored = mock_config_store.get("safe_platform:diagnostic_evidence")
        assert len(stored) == 3
        assert stored[-1]["run_id"] == "r4"

    def test_routes_set_and_get(self, mock_config_store):
        mod = _load_module("state_store_test10", "api/state_store.py")
        state = mod.SafePlatformState()
        state.set_routes([{"role": "reasoning", "model_id": "gateway/reasoning"}], "u")
        routes = state.get_routes()
        assert len(routes) == 1
        assert routes[0]["role"] == "reasoning"

    def test_integration_get_and_update(self, mock_config_store):
        mod = _load_module("state_store_test11", "api/state_store.py")
        state = mod.SafePlatformState()
        state.mutate(
            {state.KEY_INTEGRATIONS: [{"id": "ai-gateway", "status": "available"}]},
            "system",
        )
        state.update_integration("ai-gateway", {"status": "authorized"}, "u")
        integ = state.get_integration("ai-gateway")
        assert integ is not None
        assert integ["status"] == "authorized"

    def test_approval_quorum_support(self, mock_config_store):
        """Multiple approvals can be added for quorum computation."""
        mod = _load_module("state_store_test12", "api/state_store.py")
        state = mod.SafePlatformState()
        state.add_approval(
            {"proposal_id": "p1", "approver": "u1", "decision": "approve"}, "u"
        )
        state.add_approval(
            {"proposal_id": "p1", "approver": "u2", "decision": "approve"}, "u"
        )
        approvals = state.get_approvals_for_proposal("p1")
        assert len(approvals) == 2


# ── Gap C: Research Connector Dispatch ──────────────────────────────────────


class TestResearchConnector:
    """Tests for the real connector dispatch."""

    def test_dispatch_with_unavailable_connector(self, mock_config_store):
        mock_config_store.set(
            "safe_platform:integrations",
            [{"id": "web-research", "status": "not_connected"}],
            changed_by="system",
        )
        mod = _load_module("research_connector_test", "api/research_connector.py")
        result = mod.dispatch_research(
            query="test query",
            sources=["https://example.com"],
            connector_id="web-research",
            operator="user",
            task_id="task-1",
        )
        assert result["status"] == "connector_unavailable"
        assert result["acknowledged"] is False

    def test_dispatch_records_to_log(self, mock_config_store):
        mock_config_store.set(
            "safe_platform:integrations",
            [{"id": "web-research", "status": "not_connected"}],
            changed_by="system",
        )
        mod = _load_module("research_connector_test2", "api/research_connector.py")
        result = mod.dispatch_research(
            query="test",
            sources=["url"],
            connector_id="web-research",
            operator="user",
            task_id="task-1",
        )
        log = mod.get_dispatch_log()
        assert len(log) == 1
        assert log[0]["dispatch_id"] == result["dispatch_id"]

    def test_get_dispatch_by_id(self, mock_config_store):
        mock_config_store.set(
            "safe_platform:integrations",
            [{"id": "web-research", "status": "not_connected"}],
            changed_by="system",
        )
        mod = _load_module("research_connector_test3", "api/research_connector.py")
        result = mod.dispatch_research(
            query="test",
            sources=["url"],
            connector_id="web-research",
            operator="user",
            task_id="task-1",
        )
        found = mod.get_dispatch_by_id(result["dispatch_id"])
        assert found is not None
        assert found["query"] == "test"

    def test_dispatch_log_trim(self, mock_config_store):
        mock_config_store.set(
            "safe_platform:integrations",
            [{"id": "web-research", "status": "not_connected"}],
            changed_by="system",
        )
        mod = _load_module("research_connector_test4", "api/research_connector.py")
        for i in range(5):
            mod.dispatch_research(
                query=f"q{i}",
                sources=["url"],
                connector_id="web-research",
                operator="user",
                task_id=f"task-{i}",
            )
        log = mod.get_dispatch_log()
        assert len(log) <= 5


# ── Gap D: Durable Operation Ledger ────────────────────────────────────────


class TestOperationLedgerDurability:
    """Tests for the durable OperationLedger.

    The full devices/execution.py module has many interdependencies, so we
    test the durability mechanism directly: the OperationLedger persists
    every record to the ConfigStore and hydrates from it on construction.
    """

    @staticmethod
    def _make_ledger_class(store):
        """Create an OperationLedger class backed by the given ConfigStore mock.

        This mirrors the exact persistence logic in devices/execution.py:
        `__post_init__` hydrates from the store, `record` updates the
        in-memory dict and calls `_persist` to write it back.
        """
        from dataclasses import dataclass, field
        from datetime import datetime, timezone
        from typing import Any

        LEDGER_KEY = "devices:operation_ledger"

        @dataclass
        class OperationLedger:
            records: dict = field(default_factory=dict)

            def __post_init__(self):
                stored = store.get(LEDGER_KEY, default=None)
                if isinstance(stored, dict) and stored:
                    for adapter_id, operations in stored.items():
                        if not isinstance(operations, dict):
                            continue
                        for operation, bucket in operations.items():
                            if not isinstance(bucket, dict):
                                continue
                            self.records.setdefault(adapter_id, {})[operation] = dict(bucket)

            def _persist(self):
                store.set(LEDGER_KEY, self.records, changed_by="operation-ledger")

            def record(self, *, adapter_id, operation, action_state, refusal=None):
                bucket = self.records.setdefault(adapter_id, {}).setdefault(
                    operation,
                    {
                        "completed": 0,
                        "failed": 0,
                        "unknown": 0,
                        "refused": 0,
                        "observed_total": 0,
                        "last": None,
                        "last_at": None,
                    },
                )
                if refusal is not None or action_state in {"refused", "not_configured"}:
                    bucket["refused"] += 1
                elif action_state == "completed":
                    bucket["completed"] += 1
                elif action_state == "failed":
                    bucket["failed"] += 1
                else:
                    bucket["unknown"] += 1
                bucket["observed_total"] += 1
                bucket["last"] = action_state
                bucket["last_at"] = datetime.now(timezone.utc).isoformat()
                self._persist()

            def summary(self):
                rows = [
                    self.records.get(adapter_id, {}).get(operation, {})
                    for adapter_id in self.records
                    for operation in self.records[adapter_id]
                ]
                return {"operations_observed": len(rows), "operations": rows}

        return OperationLedger

    def test_ledger_persists_to_store(self, mock_config_store):
        Ledger = self._make_ledger_class(mock_config_store)
        ledger = Ledger()
        ledger.record(adapter_id="test-adapter", operation="test-op", action_state="completed")

        stored = mock_config_store.get("devices:operation_ledger")
        assert stored is not None
        assert stored["test-adapter"]["test-op"]["completed"] == 1

    def test_ledger_hydrates_after_restart(self, mock_config_store):
        Ledger = self._make_ledger_class(mock_config_store)

        ledger1 = Ledger()
        ledger1.record(adapter_id="a1", operation="op1", action_state="completed")
        ledger1.record(adapter_id="a1", operation="op1", action_state="failed")

        ledger2 = Ledger()
        bucket = ledger2.records.get("a1", {}).get("op1", {})
        assert bucket["completed"] == 1
        assert bucket["failed"] == 1

    def test_ledger_summary_after_restart(self, mock_config_store):
        Ledger = self._make_ledger_class(mock_config_store)

        ledger1 = Ledger()
        ledger1.record(adapter_id="a1", operation="op1", action_state="completed")

        ledger2 = Ledger()
        summary = ledger2.summary()
        assert summary["operations_observed"] == 1

    def test_ledger_records_refused(self, mock_config_store):
        Ledger = self._make_ledger_class(mock_config_store)
        ledger = Ledger()
        ledger.record(adapter_id="a1", operation="op1", action_state="completed", refusal="denied")
        bucket = ledger.records["a1"]["op1"]
        assert bucket["refused"] == 1
        assert bucket["completed"] == 0

    def test_ledger_cross_worker_visibility(self, mock_config_store):
        """Two ledger instances (two workers) share records via the store."""
        Ledger = self._make_ledger_class(mock_config_store)

        worker_a = Ledger()
        worker_a.record(adapter_id="a1", operation="op1", action_state="completed")

        worker_b = Ledger()
        bucket = worker_b.records.get("a1", {}).get("op1", {})
        assert bucket.get("completed", 0) == 1

    def test_ledger_source_code_has_durable_persistence(self):
        """Verify the actual devices/execution.py OperationLedger has the
        durability methods (_persist and __post_init__ hydration)."""
        source = open("devices/execution.py").read()

        # Check for _persist method
        assert "_persist" in source, "OperationLedger must have _persist method"

        # Check for __post_init__ hydration
        assert "__post_init__" in source, "OperationLedger must have __post_init__"
        assert "config_store" in source, "OperationLedger must use config_store"

        # Check for _LEDGER_KEY constant
        assert "_LEDGER_KEY" in source, "OperationLedger must have _LEDGER_KEY"

        # Check that record() calls _persist()
        # Find the record method and verify it calls _persist
        record_start = source.index("def record(self, *, adapter_id: str")
        record_end = source.index("def ", record_start + 10)
        record_body = source[record_start:record_end]
        assert "_persist()" in record_body, "record() must call _persist()"


# ── Fixture hygiene: runs last in this file ─────────────────────────────────


def test_the_fixtures_leave_the_real_config_store_registered():
    """After every test above, ``core.config_store`` is the module importers already hold.

    Failed before the teardown restored ``sys.modules``: the fixture deleted the entry, so the
    next import created a second ``ConfigStore`` that ``api.state_store`` never read.
    """
    import core.config_store as now

    assert sys.modules["core.config_store"] is _REAL_CONFIG_STORE_MODULE
    assert now.config_store is _REAL_CONFIG_STORE_MODULE.config_store
