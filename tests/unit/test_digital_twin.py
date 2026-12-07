"""Digital twin (domain 39): propagation, staleness, separation, calibration, proposal-only devices."""

from __future__ import annotations

import dataclasses

import pytest

from ai.twin import (
    CommandProposal,
    DeviceTwin,
    DeviceTwinBase,
    ObservedState,
    StateField,
    TwinError,
    TwinModel,
    calibrate,
    normalise_snapshot,
)


def graph() -> TwinModel:
    # api -> database, cache; strategy_brain -> api; report -> database
    m = TwinModel(stale_after_s=60)
    m.add_entity("database")
    m.add_entity("cache")
    m.add_entity("api", ["database", "cache"])
    m.add_entity("strategy_brain", ["api"])
    m.add_entity("report", ["database"])
    return m


def test_failure_propagates_transitively_and_is_labelled_simulation():
    sim = graph().simulate_failure("database")
    assert sim.kind == "simulation"
    assert sim.affected == ("api", "report", "strategy_brain")
    assert "cache" not in sim.affected and "database" not in sim.affected
    assert graph().simulate_failure("strategy_brain").affected == ()


def test_unknown_entity_and_graph_problems():
    with pytest.raises(TwinError):
        graph().simulate_failure("nope")
    m = TwinModel()
    m.add_entity("a", ["b"])
    m.add_entity("b", ["a"])
    assert "dependency cycle" in m.validate()
    m2 = TwinModel()
    m2.add_entity("a", ["ghost"])
    assert m2.validate() == ["a depends on undeclared ghost"]


def test_staleness_never_synced_old_and_fresh():
    m = graph()
    assert m.is_stale("api", now=1000)  # never synced is stale
    m.apply_snapshot({"components": {"api": "healthy"}}, observed_at=1000)
    assert not m.is_stale("api", now=1060)  # exactly threshold: not yet stale
    assert m.is_stale("api", now=1060.1)
    assert m.last_synced("api") == 1000
    assert "api" not in m.stale_entities(now=1030) and "cache" in m.stale_entities(now=1030)


def test_observed_and_simulated_state_stay_separate():
    m = graph()
    m.apply_snapshot({"components": {"database": "healthy", "api": "healthy"}}, 100)
    before = {n: m.observed(n) for n in m.entities}
    m.simulate_failure("database", now=101)
    m.simulate_recovery("database", now=102)
    assert {n: m.observed(n) for n in m.entities} == before  # simulation never writes observed
    assert all(s.kind == "simulation" for s in m.simulations)
    assert not any(hasattr(s, "healthy") or hasattr(s, "status") for s in m.simulations)
    assert not any(f.name == "kind" for f in dataclasses.fields(ObservedState))
    with pytest.raises(dataclasses.FrozenInstanceError):
        m.observed("api").healthy = False  # type: ignore[misc]


def test_snapshot_adapters_read_repo_shapes():
    health = {"status": "degraded", "components": {"database": "healthy", "engine": "stopped", "kill_switch": "active"}}
    o = normalise_snapshot(health, 5)
    assert o["database"].healthy and not o["engine"].healthy and not o["kill_switch"].healthy
    reg = normalise_snapshot({"database": "ok", "api": "failed", "report": "skipped"}, 5)
    assert reg["database"].healthy and not reg["api"].healthy and not reg["report"].healthy
    br = normalise_snapshot({"breakers": {"redis": {"state": "open", "failure_count": 3}, "x": {"state": "closed"}}}, 5)
    assert not br["redis"].healthy and br["x"].healthy and br["redis"].detail["failure_count"] == 3
    gw = normalise_snapshot({"ai_gateway_openai": {"state": "half_open"}}, 5)
    assert not gw["ai_gateway_openai"].healthy


def test_apply_snapshot_unknown_and_older_snapshots():
    m = graph()
    r = m.apply_snapshot({"components": {"api": "healthy", "mystery": "healthy"}}, 200)
    assert r.applied == ("api",) and r.unknown == ("mystery",)
    assert "mystery" not in m.entities  # never auto-created
    r2 = m.apply_snapshot({"components": {"api": "degraded"}}, 150)  # older: must not regress
    assert r2.ignored_older == ("api",) and m.observed("api").healthy


def test_from_components_reads_registry_deps():
    @dataclasses.dataclass
    class C:
        deps: list[str]

    m = TwinModel.from_components({"db": C([]), "api": C(["db"])})
    assert m.simulate_failure("db").affected == ("api",)


def test_recovery_only_restores_observed_down_dependents():
    m = graph()
    m.apply_snapshot(
        {
            "components": {
                "database": "degraded",
                "api": "degraded",
                "cache": "degraded",
                "strategy_brain": "degraded",
                "report": "healthy",
            }
        },
        10,
    )
    # api also needs cache, which stays down -> api and strategy_brain do not recover
    assert m.simulate_recovery("database").affected == ()
    m.apply_snapshot({"components": {"cache": "healthy"}}, 20)
    rec = m.simulate_recovery("database")
    assert rec.kind == "simulation" and rec.affected == ("api", "strategy_brain")  # report already healthy


def test_calibration_metrics_hand_checked():
    m = graph()
    sim = m.simulate_failure("database")  # predicts api, report, strategy_brain
    later = {
        "database": ObservedState("failed", False, 9),
        "api": ObservedState("failed", False, 9),
        "strategy_brain": ObservedState("failed", False, 9),
        "report": ObservedState("ok", True, 9),
        "cache": ObservedState("failed", False, 9),  # unrelated outage, not predicted
    }
    c = calibrate(sim, later)
    # predicted {api, report, brain}; actual (minus target) {api, brain, cache}; TP {api, brain}
    assert c.true_positives == ("api", "strategy_brain")
    assert c.precision == pytest.approx(2 / 3)
    assert c.recall == pytest.approx(2 / 3)


def test_calibration_edge_cases_are_undefined_not_perfect():
    m = graph()
    leaf = m.simulate_failure("strategy_brain")  # predicts nothing
    c = calibrate(leaf, {"api": ObservedState("ok", True, 1)})
    assert c.precision is None and c.recall is None
    sim = m.simulate_failure("database")
    c2 = calibrate(sim, {"api": ObservedState("failed", False, 1)})  # others absent from snapshot
    assert set(c2.unobserved_predicted) == {"report", "strategy_brain"}
    assert c2.precision == 1.0 and c2.recall == 1.0
    with pytest.raises(TwinError):
        calibrate(m.simulate_recovery("database"), {})


class Pump(DeviceTwinBase):
    def state_schema(self):
        return {"rpm": StateField("rpm", "float", "1/min"), "on": StateField("on", "bool")}

    def healthy(self, readings):
        return readings.get("rpm", 0.0) < 3000


def test_device_protocol_sync_validates_schema():
    pump = Pump("pump1", frozenset({"set_rpm"}))
    assert isinstance(pump, DeviceTwin)
    m = graph()
    m.add_device(pump, ["api"])
    assert m.observed("pump1") is None
    obs = m.sync_device(pump, {"rpm": 1200.0, "on": True}, 50)
    assert obs.healthy and m.observed("pump1").detail["rpm"] == 1200.0
    assert not m.sync_device(pump, {"rpm": 4000.0}, 51).healthy
    for bad in ({"rpm": float("nan")}, {"rpm": "fast"}, {"on": 1}, {"temp": 3}):
        with pytest.raises(TwinError):
            pump.sync(bad, 52)
    assert m.simulate_failure("api").affected == ("pump1", "strategy_brain")


def test_device_twin_is_proposal_only():
    pump = Pump("pump1", frozenset({"set_rpm"}))
    p = pump.propose_command("set_rpm", {"rpm": 900}, "reduce load", now=1.0)
    assert isinstance(p, CommandProposal) and p.executed is False and p.requires_approval is True
    with pytest.raises(TwinError):
        pump.propose_command("self_destruct", {}, "x", 1.0)
    with pytest.raises(TwinError):
        CommandProposal("d", "c", {}, "r", 1.0, executed=True)
    with pytest.raises(TwinError):
        CommandProposal("d", "c", {}, "r", 1.0, requires_approval=False)
    with pytest.raises(TwinError):
        CommandProposal("d", "c", {}, "  ", 1.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.executed = True  # type: ignore[misc]
    # structural guarantee: no execution verb anywhere on the contract
    for verb in ("execute", "run", "send", "dispatch", "apply_command"):
        assert not hasattr(pump, verb) and verb not in DeviceTwin.__dict__
