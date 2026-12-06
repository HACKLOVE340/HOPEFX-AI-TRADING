"""``ai.instances.scaler.InstanceScaler``: persistence, approval and budget paths.

A dict-backed fake ConfigStore stands in for ``core.config_store``; a fake
registry stands in for ``ai.agent.registry`` so no global state is touched.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from ai.instances import scaler as scaler_mod
from ai.instances.scaler import AgentInstance, InstanceScaler, InstanceStatus

pytestmark = pytest.mark.unit


class FakeStore:
    def __init__(self, data=None, get_exc=None, set_exc=None):
        self.data = dict(data or {})
        self.get_exc = get_exc
        self.set_exc = set_exc
        self.sets = []

    def get(self, key, default=None):
        if self.get_exc:
            raise self.get_exc
        return self.data.get(key, default)

    def set(self, key, value):
        if self.set_exc:
            raise self.set_exc
        self.sets.append(key)
        self.data[key] = value


class FakeRegistry:
    def __init__(self, spec=None, exc=None):
        self.spec = spec
        self.exc = exc

    def resolve(self, role_id):
        if self.exc:
            raise self.exc
        return self.spec


def spec(status="approved", budget=1.0, purpose="Trade review", tier="observe", timeout=30.0):
    return SimpleNamespace(status=status, max_budget=budget, purpose=purpose, tier=tier, timeout_seconds=timeout)


@pytest.fixture(autouse=True)
def store_available(monkeypatch):
    monkeypatch.setattr(scaler_mod, "_CONFIG_STORE_AVAILABLE", True)


class TestSpawn:
    def test_registry_spec_populates_instance(self):
        reg = FakeRegistry(spec(budget=5.0, purpose="Review", tier="advise", timeout=12.0))
        inst = InstanceScaler(reg).spawn("r1", workload="w")
        assert (inst.role_purpose, inst.tier, inst.max_budget, inst.timeout_seconds) == ("Review", "advise", 5.0, 12.0)
        assert inst.workload == "w"
        assert inst.status == InstanceStatus.SPAWNED
        assert inst._approved is True

    def test_unapproved_spec_marks_instance_unapproved(self):
        inst = InstanceScaler(FakeRegistry(spec(status="draft"))).spawn("r1")
        assert inst._approved is False

    def test_spec_without_status_attribute_is_unapproved(self):
        bare = SimpleNamespace(max_budget=1.0, purpose="", tier="observe", timeout_seconds=5.0)
        inst = InstanceScaler(FakeRegistry(bare)).spawn("r1")
        assert inst._approved is False
        assert inst.role_purpose == "Instance of r1"  # empty purpose falls back

    def test_registry_error_falls_back_to_defaults(self):
        inst = InstanceScaler(FakeRegistry(exc=RuntimeError("down"))).spawn("r1")
        assert (inst.tier, inst.max_budget, inst.timeout_seconds) == ("observe", 1.0, 60.0)
        assert inst._approved is False

    def test_registry_returning_none_keeps_defaults(self):
        inst = InstanceScaler(FakeRegistry(None)).spawn("r1")
        assert inst.role_purpose == "Instance of r1"

    def test_per_call_registry_overrides_constructor_registry(self):
        s = InstanceScaler(FakeRegistry(spec(status="draft")))
        inst = s.spawn("r1", registry=FakeRegistry(spec(status="approved")))
        assert inst._approved is True

    def test_no_registry_spawns_synthetic_unapproved_instance(self):
        inst = InstanceScaler().spawn("r1")
        assert inst._approved is False

    def test_budget_exhaustion_refuses_after_ten_instances(self):
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)))
        for _ in range(10):
            s.spawn("r1")
        with pytest.raises(ValueError, match="exhausted its budget"):
            s.spawn("r1")

    def test_budget_pct_is_clamped(self):
        assert InstanceScaler(budget_per_instance_pct=0)._budget_per_instance_pct == 0.01
        assert InstanceScaler(budget_per_instance_pct=7)._budget_per_instance_pct == 1.0

    def test_zero_budget_role_reserves_nothing(self):
        s = InstanceScaler(FakeRegistry(spec(budget=0.0)))
        # used (0.0) >= max_budget (0.0) - eps, so a zero-budget role cannot spawn at all.
        with pytest.raises(ValueError):
            s.spawn("r1")


class TestStartAndTransitions:
    def test_unapproved_instance_cannot_start(self):
        s = InstanceScaler()
        inst = s.spawn("r1")
        assert s.start(inst.instance_id) is False
        assert inst.status == InstanceStatus.SPAWNED

    def test_approved_instance_starts_once(self):
        s = InstanceScaler(FakeRegistry(spec()))
        inst = s.spawn("r1")
        assert s.start(inst.instance_id) is True
        assert inst.status == InstanceStatus.RUNNING
        assert inst.started_at is not None
        assert s.start(inst.instance_id) is False  # no longer SPAWNED

    def test_start_unknown_instance(self):
        assert InstanceScaler().start("nope") is False

    def test_start_reverifies_through_registry_when_flag_missing(self):
        reg = FakeRegistry(spec(status="draft"))
        s = InstanceScaler(reg)
        inst = s.spawn("r1")
        reg.spec = spec(status="approved")  # approved after spawn
        assert s.start(inst.instance_id) is True
        assert inst._approved is True

    def test_start_swallows_registry_errors_and_refuses(self):
        reg = FakeRegistry(spec(status="draft"))
        s = InstanceScaler(reg)
        inst = s.spawn("r1")
        reg.exc = RuntimeError("down")
        assert s.start(inst.instance_id) is False

    def test_complete_releases_budget_and_records_result(self):
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)))
        inst = s.spawn("r1")
        assert s._role_budget_used["r1"] == pytest.approx(0.1)
        assert s.complete(inst.instance_id, result="done", progress=0.9) is True
        assert (inst.status, inst.result, inst.progress) == (InstanceStatus.COMPLETED, "done", 0.9)
        assert inst.completed_at is not None
        assert s._role_budget_used["r1"] == 0.0

    def test_release_is_idempotent(self):
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)))
        a = s.spawn("r1")
        b = s.spawn("r1")
        s.complete(a.instance_id)
        s.complete(a.instance_id)  # second release must not eat b's reservation
        assert s._role_budget_used["r1"] == pytest.approx(0.1)
        s.terminate(b.instance_id)
        assert s._role_budget_used["r1"] == 0.0

    def test_fail_and_terminate_release_budget(self):
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)))
        f = s.spawn("r1")
        t = s.spawn("r1")
        assert s.fail(f.instance_id, "boom") is True
        assert (f.status, f.result) == (InstanceStatus.FAILED, "boom")
        assert s.terminate(t.instance_id) is True
        assert t.status == InstanceStatus.TERMINATED
        assert s._role_budget_used["r1"] == 0.0

    @pytest.mark.parametrize("method", ["complete", "fail", "terminate"])
    def test_unknown_instance_returns_false(self, method):
        assert getattr(InstanceScaler(), method)("ghost") is False

    def test_released_budget_allows_new_spawn(self):
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)))
        made = [s.spawn("r1") for _ in range(10)]
        s.complete(made[0].instance_id)
        assert s.spawn("r1").status == InstanceStatus.SPAWNED


class TestScale:
    def test_scale_up_stops_at_budget(self):
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)))
        got = s.scale_up("r1", 15, workload="w")
        assert len(got) == 10
        assert all(i.workload == "w" for i in got)

    def test_scale_down_keeps_completed_by_default(self):
        s = InstanceScaler(FakeRegistry(spec()))
        done = s.spawn("r1")
        run = s.spawn("r1")
        spawned = s.spawn("r1")
        other = s.spawn("r2")
        s.start(run.instance_id)
        s.complete(done.instance_id)
        assert s.scale_down("r1") == 2
        assert done.status == InstanceStatus.COMPLETED
        assert run.status == spawned.status == InstanceStatus.TERMINATED
        assert other.status == InstanceStatus.SPAWNED  # other role untouched

    def test_scale_down_without_keep_still_ignores_terminal_states(self):
        s = InstanceScaler(FakeRegistry(spec()))
        done = s.spawn("r1")
        s.complete(done.instance_id)
        assert s.scale_down("r1", keep_completed=False) == 0
        assert done.status == InstanceStatus.COMPLETED

    def test_scale_down_nothing_to_do_does_not_persist(self):
        store = FakeStore()
        s = InstanceScaler(config_store=store)
        assert s.scale_down("none") == 0
        assert store.sets == []


class TestListAndStats:
    def test_filters_and_stats(self):
        s = InstanceScaler(FakeRegistry(spec()))
        a = s.spawn("r1")
        b = s.spawn("r1")
        c = s.spawn("r2")
        s.start(a.instance_id)
        assert {i.instance_id for i in s.list_instances()} == {a.instance_id, b.instance_id, c.instance_id}
        assert [i.instance_id for i in s.list_instances(role_id="r2")] == [c.instance_id]
        assert [i.instance_id for i in s.list_instances(status=InstanceStatus.RUNNING)] == [a.instance_id]
        assert s.list_instances(role_id="r1", status=InstanceStatus.COMPLETED) == []
        st = s.stats()
        assert st["total_instances"] == 3
        assert st["by_status"] == {"running": 1, "spawned": 2}
        assert st["by_role"] == {"r1": 2, "r2": 1}
        assert st["active_roles"] == 2

    def test_to_dict_stringifies_status(self):
        inst = AgentInstance("i", "r", "p", "observe", 1.0, 5.0, created_at=time.time())
        d = inst.to_dict()
        assert d["status"] == "spawned"
        assert d["instance_id"] == "i"
        assert d["started_at"] is None


class TestPersistence:
    def test_state_is_written_and_reloaded(self):
        store = FakeStore()
        s = InstanceScaler(FakeRegistry(spec(budget=1.0)), config_store=store)
        inst = s.spawn("r1", workload="w")
        assert "agent_scaler:instances" in store.sets
        saved = store.data["agent_scaler:instances"][inst.instance_id]
        assert saved["role_id"] == "r1" and saved["workload"] == "w"
        assert store.data["agent_scaler:role_budget_used"] == {"r1": pytest.approx(0.1)}

        reborn = InstanceScaler(config_store=store)
        assert set(reborn._instances) == {inst.instance_id}
        assert reborn._instances[inst.instance_id].workload == "w"
        assert reborn._role_budget_used == {"r1": pytest.approx(0.1)}

    def test_reload_ignores_malformed_entries(self):
        store = FakeStore(
            {
                "agent_scaler:instances": {"good": {"role_id": "r"}, "bad": "not-a-dict"},
                "agent_scaler:role_budget_used": {"r": 0.5, "x": "str", "y": 2},
            }
        )
        s = InstanceScaler(config_store=store)
        assert set(s._instances) == {"good"}
        assert s._instances["good"].tier == "observe"
        assert s._role_budget_used == {"r": 0.5, "y": 2.0}

    def test_non_dict_stored_values_are_ignored(self):
        store = FakeStore({"agent_scaler:instances": [1], "agent_scaler:role_budget_used": "zzz"})
        s = InstanceScaler(config_store=store)
        assert s._instances == {} and s._role_budget_used == {}

    def test_load_failure_starts_empty(self):
        s = InstanceScaler(config_store=FakeStore(get_exc=RuntimeError("down")))
        assert s._instances == {}

    def test_persist_failure_does_not_break_spawn(self):
        s = InstanceScaler(config_store=FakeStore(set_exc=RuntimeError("ro")))
        assert s.spawn("r1").instance_id in s._instances

    def test_no_store_means_no_persistence(self):
        s = InstanceScaler()
        assert s._store_available is False
        s._persist_state()  # no-op, must not raise

    def test_store_unavailable_flag_disables_loading(self, monkeypatch):
        monkeypatch.setattr(scaler_mod, "_CONFIG_STORE_AVAILABLE", False)
        store = FakeStore({"agent_scaler:instances": {"x": {"role_id": "r"}}})
        s = InstanceScaler(config_store=store)
        assert s._instances == {}
