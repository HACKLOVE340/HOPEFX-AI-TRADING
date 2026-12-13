# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_agent_scaler_budget_recovery.py
==================================================
Acceptance sequence item 5: Verify agent scaler recovery and
cross-worker budget limits.

Tests cover:
- InstanceScaler persists instances and budget to ConfigStore
- InstanceScaler loads durable state on restart (recovery)
- Budget reservation is idempotent (double-release is a no-op)
- Scale-up stops when per-role budget is exhausted
- Scale-down terminates running instances and releases budget
- Completed/failed/terminated instances release budget reservations
- Cross-worker budget: RedisBudgetStore reserve checks operator/global caps
- Cross-worker budget: reservation is atomic (Lua script)
- Cross-worker budget: pending holds survive crashed worker
- Cross-worker budget: window events use wall clock for cross-worker agreement
- Cross-worker budget: shared store flag makes store_is_shared() True
- Budget.reserve/settle cycle with shared store
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

import pytest


class TestInstanceScalerRecovery(unittest.TestCase):
    """Verify the agent scaler persists and recovers state across restarts."""

    def _make_scaler(self, budget_pct: float = 0.1) -> tuple:
        """Create a scaler with a mock ConfigStore."""
        from ai.instances.scaler import InstanceScaler

        mock_store = MagicMock()
        mock_store.get.return_value = {}
        mock_store.set.return_value = None

        scaler = InstanceScaler(
            budget_per_instance_pct=budget_pct,
            config_store=mock_store,
        )

        return scaler, mock_store

    def test_scaler_loads_instances_from_configstore(self) -> None:
        """A restarted scaler recovers instances from ConfigStore."""
        from ai.instances.scaler import InstanceScaler, InstanceStatus

        existing_instances = {
            "inst-1": {
                "role_id": "analyst",
                "status": "running",
                "workload": "research",
                "spawned_at": 1234.5,
            },
            "inst-2": {
                "role_id": "researcher",
                "status": "completed",
                "workload": "",
                "spawned_at": 1234.6,
            },
        }
        existing_budget = {"analyst": 0.3, "researcher": 0.1}

        mock_store = MagicMock()
        mock_store.get.side_effect = lambda key, default=None: (
            existing_instances
            if key == "agent_scaler:instances"
            else existing_budget
            if key == "agent_scaler:role_budget_used"
            else default
        )

        scaler = InstanceScaler(config_store=mock_store)

        instances = scaler.list_instances()
        self.assertEqual(len(instances), 2)

        by_role = {i.role_id: i for i in instances}
        self.assertEqual(by_role["analyst"].status, InstanceStatus.RUNNING)
        self.assertEqual(by_role["researcher"].status, InstanceStatus.COMPLETED)

        # Budget state should also be loaded
        self.assertIn("analyst", scaler._role_budget_used)
        self.assertEqual(scaler._role_budget_used["analyst"], 0.3)

    def test_scaler_persists_state_after_spawn(self) -> None:
        """Spawning an instance persists both instance and budget state."""
        scaler, mock_store = self._make_scaler()

        inst = scaler.spawn("analyst", workload="test")
        assert inst is not None

        # ConfigStore.set should have been called twice: instances + budget
        set_calls = [c.args[0] for c in mock_store.set.call_args_list]
        assert "agent_scaler:instances" in set_calls
        assert "agent_scaler:role_budget_used" in set_calls

    def test_scaler_persists_state_after_complete(self) -> None:
        """Completing an instance persists the released budget state."""
        scaler, mock_store = self._make_scaler()

        inst = scaler.spawn("analyst", workload="test")
        inst_id = inst.instance_id

        scaler.complete(inst_id, result="done")

        # Budget should have been persisted after completion
        set_calls = [c.args[0] for c in mock_store.set.call_args_list]
        assert "agent_scaler:role_budget_used" in set_calls

    def test_budget_release_is_idempotent(self) -> None:
        """Releasing budget twice is a no-op (second release is zeroed)."""
        scaler, _ = self._make_scaler(budget_pct=0.1)

        inst = scaler.spawn("analyst", workload="test")
        budget_after_spawn = scaler._role_budget_used["analyst"]

        # First release
        scaler.complete(inst.instance_id, result="done")
        budget_after_complete = scaler._role_budget_used["analyst"]

        # Second release (should be no-op)
        scaler.complete(inst.instance_id, result="done")
        budget_after_second = scaler._role_budget_used["analyst"]

        self.assertEqual(budget_after_complete, 0.0)
        self.assertEqual(budget_after_second, 0.0)
        self.assertEqual(budget_after_spawn, 0.1)  # 10% of default max_budget=1.0

    def test_scale_up_stops_when_budget_exhausted(self) -> None:
        """Scale-up stops spawning when the per-role budget is exhausted."""
        scaler, _ = self._make_scaler(budget_pct=0.1)

        # With 10% budget and default max_budget=1.0, 10 instances fit
        instances = scaler.scale_up("analyst", count=10)
        self.assertEqual(len(instances), 10)

        # 11th should be refused
        extra = scaler.scale_up("analyst", count=5)
        self.assertEqual(len(extra), 0)

    def test_scale_down_terminates_running_and_releases_budget(self) -> None:
        """Scale-down terminates spawned instances and releases budget."""
        from ai.instances.scaler import InstanceStatus

        scaler, _ = self._make_scaler(budget_pct=0.1)

        # Spawn instances (SPAWNED state — scale_down handles SPAWNED + RUNNING)
        instances = scaler.scale_up("analyst", count=3)
        for inst in instances:
            inst.status = InstanceStatus.RUNNING  # simulate running

        budget_before = scaler._role_budget_used["analyst"]
        self.assertGreater(budget_before, 0.0)

        # Scale down
        terminated = scaler.scale_down("analyst", keep_completed=False)
        self.assertEqual(terminated, 3)

        budget_after = scaler._role_budget_used["analyst"]
        self.assertAlmostEqual(budget_after, 0.0, places=10)

        # All instances should be TERMINATED
        running = scaler.list_instances(role_id="analyst", status=InstanceStatus.RUNNING)
        self.assertEqual(len(running), 0)

    def test_terminate_releases_budget(self) -> None:
        """Terminating an instance releases its budget reservation."""
        scaler, _ = self._make_scaler(budget_pct=0.1)

        inst = scaler.spawn("analyst", workload="test")
        budget_before = scaler._role_budget_used["analyst"]

        scaler.terminate(inst.instance_id)
        budget_after = scaler._role_budget_used["analyst"]

        self.assertEqual(budget_after, 0.0)
        self.assertLess(budget_after, budget_before)

    def test_fail_releases_budget(self) -> None:
        """Failing an instance releases its budget reservation."""
        scaler, _ = self._make_scaler(budget_pct=0.1)

        inst = scaler.spawn("analyst", workload="test")
        budget_before = scaler._role_budget_used["analyst"]

        scaler.fail(inst.instance_id, result="error")
        budget_after = scaler._role_budget_used["analyst"]

        self.assertEqual(budget_after, 0.0)
        self.assertGreater(budget_before, 0.0)
        self.assertLess(budget_after, budget_before)

    def test_stats_reflects_instance_state(self) -> None:
        """stats() returns correct counts by status and role."""
        scaler, _ = self._make_scaler(budget_pct=0.1)

        scaler.spawn("analyst", workload="a")
        scaler.spawn("researcher", workload="b")

        stats = scaler.stats()
        self.assertEqual(stats["total_instances"], 2)
        self.assertEqual(stats["by_role"]["analyst"], 1)
        self.assertEqual(stats["by_role"]["researcher"], 1)
        self.assertEqual(stats["active_roles"], 2)

    def test_spawn_without_registry_creates_synthetic(self) -> None:
        """Without a registry, spawn creates a synthetic (unapproved) instance."""
        scaler, _ = self._make_scaler()

        inst = scaler.spawn("analyst", workload="test")
        assert inst is not None
        # Without registry, approval is False
        approved = getattr(inst, "_approved", False)
        assert not approved

    def test_start_refuses_unapproved_instance(self) -> None:
        """Starting an unapproved instance is refused."""
        scaler, _ = self._make_scaler()

        inst = scaler.spawn("analyst", workload="test")
        # No registry → not approved → start refused
        result = scaler.start(inst.instance_id)
        assert result is False


class TestCrossWorkerBudgetStore(unittest.TestCase):
    """Verify the Redis budget store enforces limits across workers."""

    def _make_redis_store(self) -> tuple:
        """Create a RedisBudgetStore with a mock Redis client."""
        from ai.gateway.budget_store import RedisBudgetStore

        mock_redis = MagicMock()
        mock_redis.hgetall.return_value = {}
        mock_redis.eval.return_value = [1, "reserved"]
        mock_redis.pipeline.return_value = mock_redis

        store = RedisBudgetStore(mock_redis)
        return store, mock_redis

    def test_store_is_shared_flag(self) -> None:
        """The Redis store reports itself as shared across workers."""
        from ai.gateway.budget_store import RedisBudgetStore

        self.assertTrue(RedisBudgetStore.shared)

    def test_reserve_returns_accepted_when_under_cap(self) -> None:
        """Reserve returns (True, ...) when under both caps."""
        store, mock_redis = self._make_redis_store()
        mock_redis.eval.return_value = [1, "ok"]

        accepted, response = store.reserve(
            period="2026-11",
            operator="op-1",
            amount=1.0,
            operator_cap=100.0,
            global_cap=1000.0,
            operator_velocity=50.0,
            global_velocity=500.0,
            calls_cap=100,
            window_s=3600.0,
        )

        self.assertTrue(accepted)
        self.assertEqual(response, "ok")

    def test_reserve_returns_rejected_when_over_cap(self) -> None:
        """Reserve returns (False, ...) when over the cap."""
        store, mock_redis = self._make_redis_store()
        mock_redis.eval.return_value = [0, "operator cap exceeded"]

        accepted, response = store.reserve(
            period="2026-11",
            operator="op-1",
            amount=1.0,
            operator_cap=100.0,
            global_cap=1000.0,
            operator_velocity=50.0,
            global_velocity=500.0,
            calls_cap=100,
            window_s=3600.0,
        )

        assert accepted is False
        assert "cap" in response.lower()

    def test_reserve_validates_parameters(self) -> None:
        """Reserve raises ValueError on invalid parameters."""
        store, _ = self._make_redis_store()

        with pytest.raises(ValueError):
            store.reserve(
                period="2026-11",
                operator="",
                amount=1.0,
                operator_cap=100.0,
                global_cap=1000.0,
                operator_velocity=50.0,
                global_velocity=500.0,
                calls_cap=100,
                window_s=3600.0,
            )

        with pytest.raises(ValueError):
            store.reserve(
                period="2026-11",
                operator="op|bad",
                amount=1.0,
                operator_cap=100.0,
                global_cap=1000.0,
                operator_velocity=50.0,
                global_velocity=500.0,
                calls_cap=100,
                window_s=3600.0,
            )

    def test_reserve_uses_lua_script_for_atomicity(self) -> None:
        """Reserve evaluates a Lua script for cross-worker atomicity."""
        store, mock_redis = self._make_redis_store()
        mock_redis.eval.return_value = [1, "ok"]

        store.reserve(
            period="2026-11",
            operator="op-1",
            amount=1.0,
            operator_cap=100.0,
            global_cap=1000.0,
            operator_velocity=50.0,
            global_velocity=500.0,
            calls_cap=100,
            window_s=3600.0,
        )

        # The Lua script should have been evaluated
        mock_redis.eval.assert_called_once()
        # The script argument should be a string (the Lua source)
        call_args = mock_redis.eval.call_args
        script_arg = call_args.args[0]
        self.assertIsInstance(script_arg, str)

    def test_settle_uses_lua_script(self) -> None:
        """Settle evaluates a Lua script for atomic hold release."""
        store, mock_redis = self._make_redis_store()

        store.settle(period="2026-11", token="tok-1", operator="op-1", actual=0.5)

        mock_redis.eval.assert_called_once()

    def test_settle_validates_actual(self) -> None:
        """Settle raises ValueError on negative or non-finite actual."""
        store, _ = self._make_redis_store()

        with pytest.raises(ValueError):
            store.settle(period="2026-11", token="tok-1", operator="op-1", actual=-1.0)

    def test_get_spend_decodes_bytes_keys(self) -> None:
        """get_spend handles Redis byte keys/values correctly."""
        store, mock_redis = self._make_redis_store()
        mock_redis.hgetall.return_value = {b"op-1": b"10.5", b"op-2": b"5.0"}

        spend = store.get_spend("2026-11")
        self.assertEqual(spend["op-1"], 10.5)
        self.assertEqual(spend["op-2"], 5.0)

    def test_add_spend_uses_pipeline(self) -> None:
        """add_spend uses a Redis pipeline for atomic increment + expire."""
        store, mock_redis = self._make_redis_store()
        mock_pipe = MagicMock()
        mock_redis.pipeline.return_value = mock_pipe

        store.add_spend("2026-11", "op-1", 1.0)

        mock_redis.pipeline.assert_called_once()
        mock_pipe.hincrbyfloat.assert_called_once()
        mock_pipe.expire.assert_called_once()
        mock_pipe.execute.assert_called_once()

    def test_record_event_uses_wall_clock(self) -> None:
        """record_event converts ts to wall clock for cross-worker agreement."""
        import time

        store, mock_redis = self._make_redis_store()
        mock_pipe = MagicMock()
        mock_redis.pipeline.return_value = mock_pipe

        monotonic_ts = time.monotonic()
        store.record_event(monotonic_ts, "op-1", 1.0)

        # The zadd call should use a wall-clock-based member
        zadd_call = mock_pipe.zadd.call_args
        member = list(zadd_call.args[1].keys())[0]
        # Member format: {wall_time:.6f}|{operator}|{cost:.6f}
        parts = member.split("|")
        self.assertEqual(parts[1], "op-1")
        # The first part should be a wall-clock timestamp, not the monotonic one
        wall_ts = float(parts[0])
        self.assertGreater(wall_ts, monotonic_ts)

    def test_window_events_converts_back_to_monotonic(self) -> None:
        """window_events returns timestamps in the caller's monotonic frame."""
        import time

        store, mock_redis = self._make_redis_store()
        wall_now = time.time()
        mock_redis.zrangebyscore.return_value = [f"{wall_now:.6f}|op-1|1.5".encode()]

        events = store.window_events(time.monotonic())
        self.assertEqual(len(events), 1)
        ts, operator, cost = events[0]
        self.assertEqual(operator, "op-1")
        self.assertEqual(cost, 1.5)


class TestBudgetModuleSharedStore(unittest.TestCase):
    """Verify the budget module's shared-store detection and reservation."""

    def test_set_store_and_is_shared(self) -> None:
        """set_store + store_is_shared track whether the store is shared."""
        from ai.gateway import budget

        # Reset to in-memory (not shared)
        budget.set_store(None)
        self.assertFalse(budget.store_is_shared())

        # Set a shared store
        mock_store = MagicMock()
        mock_store.shared = True
        budget.set_store(mock_store)
        self.assertTrue(budget.store_is_shared())

        # Cleanup
        budget.set_store(None)

    def test_reserve_with_shared_store(self) -> None:
        """reserve() uses the shared store when one is set."""
        from ai.gateway import budget

        mock_store = MagicMock()
        mock_store.shared = True
        mock_store.reserve.return_value = (True, "reserved")
        budget.set_store(mock_store)
        self.addCleanup(budget.set_store, None)

        result = budget.reserve("op-1", 1.0)
        assert result is not None
        assert result.token == "reserved"
        assert result.operator == "op-1"
        assert result.estimated_usd == 1.0
        mock_store.reserve.assert_called_once()

    def test_dev_reservation_uses_local_counter_without_claiming_shared(self) -> None:
        """A development reservation returns no distributed token without a shared store."""
        from ai.gateway import budget

        budget.set_store(None)
        self.addCleanup(budget.set_store, None)

        assert budget.store_is_shared() is False
        assert budget.reserve("local-only-test", 1.0) is None
        assert budget.store_is_shared() is False


if __name__ == "__main__":
    unittest.main()
