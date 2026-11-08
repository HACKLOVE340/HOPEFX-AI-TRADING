"""Strategic planning (crosswalk 3.4.08)."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ai.jobs.durable import TaskSpec
from ai.planning.strategic import (
    Goal,
    Milestone,
    Objective,
    Plan,
    PlanRefused,
    PlanTask,
    compare_scenarios,
)

DEADLINE = datetime(2027, 3, 31, tzinfo=UTC)


def _goal() -> Goal:
    return Goal("docs-coverage", (Objective("coverage_pct", 80.0), Objective("open_findings", 5, "<=")), DEADLINE)


def _plan(**kw) -> Plan:
    ms = [Milestone("research"), Milestone("build")]
    tasks = [
        PlanTask("survey", "research", 2, resources={"hours": 10}),
        PlanTask("design", "research", 3, ("survey",), {"hours": 15}),
        PlanTask("prototype", "build", 5, ("design",), {"hours": 30}),
        PlanTask("docs", "build", 1, ("survey",), {"hours": 5}),
        PlanTask("review", "build", 2, ("prototype", "docs"), {"hours": 5}),
    ]
    return Plan(_goal(), ms, kw.pop("tasks", tasks), budget=kw.pop("budget", {"hours": 100}), **kw)


def test_goal_needs_measurable_objective_and_aware_deadline():
    with pytest.raises(PlanRefused):
        Goal("x", (), DEADLINE)
    with pytest.raises(PlanRefused):
        Goal("x", (Objective("m", 1),), datetime(2027, 1, 1))
    g = _goal()
    assert g.evaluate({"coverage_pct": 85, "open_findings": 9}) == {"coverage_pct": True, "open_findings": False}
    assert g.evaluate({})["coverage_pct"] is None


def test_hierarchy_and_order():
    p = _plan()
    assert p.hierarchy() == {"research": ["survey", "design"], "build": ["prototype", "docs", "review"]}
    names = [t.name for t in p.order()]
    assert names.index("survey") < names.index("design") < names.index("prototype") < names.index("review")


def test_cycle_and_unknown_dependency_refused():
    with pytest.raises(PlanRefused, match="cycle"):
        _plan(tasks=[PlanTask("a", "research", 1, ("b",)), PlanTask("b", "research", 1, ("a",))])
    with pytest.raises(PlanRefused, match="unknown"):
        _plan(tasks=[PlanTask("a", "research", 1, ("ghost",))])


def test_budget_constraint_refused():
    with pytest.raises(PlanRefused, match="budget"):
        _plan(budget={"hours": 50})
    assert _plan().resource_use() == {"hours": 65.0}


def test_critical_path():
    path, length = _plan().critical_path()
    assert path == ["survey", "design", "prototype", "review"]
    assert length == 12


@pytest.mark.parametrize(
    "bad",
    [
        lambda: PlanTask("place order", "research", 1),
        lambda: PlanTask("x", "research", 1, description="call the broker API"),
        lambda: Milestone("raise risk limit"),
        lambda: Goal("increase leverage", (Objective("m", 1),), DEADLINE),
        lambda: Objective("trading_pnl", 1),
    ],
)
def test_trading_actions_refused(bad):
    with pytest.raises(PlanRefused, match="trading"):
        bad()


def test_milestone_failure_blocks_dependents_and_is_recorded():
    p = _plan()
    blocked = p.mark_milestone_failed("research", reason="survey found no data", by="alice")
    assert blocked == ["docs", "prototype", "review"]
    assert p.version == 2 and p.revisions[-1].reason == "survey found no data"
    with pytest.raises(PlanRefused):
        p.mark_milestone_failed("research", reason="", by="alice")


def test_revision_on_assumption_change_validates_first():
    p = _plan()
    p.revise(reason="vendor slipped", by="bob", assumptions={"vendor": "late"})
    assert p.assumptions == {"vendor": "late"} and p.version == 2
    before = list(p.tasks)
    with pytest.raises(PlanRefused):
        p.revise(reason="bad", by="bob", tasks=[PlanTask("a", "research", 1, ("a",))])
    assert p.tasks == before and p.version == 2


def test_scenarios_scored_as_estimates():
    fast = _plan()
    slow = _plan(tasks=[PlanTask("survey", "research", 20, resources={"hours": 10})])
    res = compare_scenarios(
        {"fast": fast, "slow": slow},
        {"speed": lambda pl: -pl.critical_path()[1], "cost": lambda pl: -pl.resource_use()["hours"]},
        {"speed": 1.0, "cost": 0.0},
    )
    assert [r.name for r in res] == ["fast", "slow"]
    assert all("ESTIMATE" in r.label for r in res)


def test_export_to_durable_specs_does_not_run():
    calls = []
    p = _plan()
    specs = p.to_task_specs(owner="alice", bind=lambda t: lambda ctx: calls.append(t.name))
    assert all(isinstance(s, TaskSpec) for s in specs)
    assert [s.name for s in specs] == ["docs-coverage/research", "docs-coverage/build"]
    build = specs[1]
    assert {s.name for s in build.steps} == {"prototype", "docs", "review"}
    assert build.params["external_depends_on"]["prototype"] == ["design"]
    assert calls == []
    p.mark_milestone_failed("research", reason="x", by="a")
    assert [s.name for s in p.to_task_specs(owner="a")] == ["docs-coverage/build"]


def test_module_is_not_wired_to_trading_or_network():
    banned = {"backtesting", "risk", "execution", "brokers", "socket", "requests", "httpx", "urllib", "subprocess"}
    for f in Path("ai/planning").glob("*.py"):
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
            for m in mods:
                assert m.split(".")[0] not in banned, f"{f}: {m}"
