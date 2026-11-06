"""The agent runtime's refusals, and what a run reports when a step does not succeed.

The runtime is the only place a reviewed plan is executed. These tests check that
malformed or unassignable plans are refused before anything runs, and that a
step which is refused, raises, times out, or finds the read pool full is reported
as a failure of that step, never as success. The tool bus is a stub, so no
department is invoked.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from ai.agent import orchestrator, runtime
from ai.agent.orchestrator import Step
from ai.jobs.read_pool import ReadCapacityFull


class _Bus:
    def publish(self, *_args, **_kwargs):
        return SimpleNamespace(delivered=1, failed=(), fanout="", rejected="")


class _ToolBus:
    """Answers each qualified tool with a fixed behaviour, and records the calls."""

    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls: list[str] = []

    def invoke(self, qualified, **_kwargs):
        self.calls.append(qualified)
        return self.behaviour(qualified)


@pytest.fixture
def stub_bus(monkeypatch):
    monkeypatch.setattr(runtime, "get_agent_bus", lambda: _Bus())

    def install(behaviour):
        tool_bus = _ToolBus(behaviour)
        monkeypatch.setattr(runtime, "build_tool_bus", lambda **_: tool_bus)
        return tool_bus

    return install


def _run(**overrides):
    kwargs = {"request": "look", "tools": ["risk_compliance.check_drawdown"], "operator": "op-1"}
    kwargs.update(overrides)
    return asyncio.run(runtime.execute_read_only(**kwargs))


class TestReadOnlyRefusals:
    def test_an_empty_operator_scope_is_refused(self):
        with pytest.raises(ValueError, match="operator scope"):
            _run(operator="   ")

    def test_a_plan_with_no_tools_is_refused(self):
        with pytest.raises(runtime.OrchestrationRefused, match="no executable tools"):
            _run(tools=[])

    def test_a_tool_name_without_a_department_is_refused(self):
        with pytest.raises(runtime.OrchestrationRefused, match="department.action"):
            _run(tools=["read"])

    @pytest.mark.parametrize("bad", [0, 99, "4", 2.5])
    def test_parallelism_outside_the_bounds_is_refused(self, bad):
        with pytest.raises(ValueError, match="max_parallel"):
            _run(max_parallel=bad)

    @pytest.mark.parametrize("bad", [0.1, 500.0])
    def test_a_deadline_outside_the_bounds_is_refused(self, bad):
        with pytest.raises(ValueError, match="deadline_s"):
            _run(deadline_s=bad)


class TestSynchronousRefusals:
    def test_an_empty_operator_scope_is_refused(self, stub_bus):
        plan = orchestrator.decompose(
            "look", [Step(task_id="t1", department="risk_compliance", action="check_drawdown", params={})]
        )
        with pytest.raises(ValueError, match="operator scope"):
            runtime.execute(plan, tool_bus=stub_bus(lambda q: None), agent_bus=_Bus(), operator="")

    def test_parallelism_outside_the_bounds_is_refused(self, stub_bus):
        plan = orchestrator.decompose(
            "look", [Step(task_id="t1", department="risk_compliance", action="check_drawdown", params={})]
        )
        with pytest.raises(ValueError, match="max_parallel"):
            runtime.execute(plan, tool_bus=stub_bus(lambda q: None), agent_bus=_Bus(), operator="op-1", max_parallel=0)

    def test_a_plan_with_unassignable_work_is_refused_whole(self, stub_bus):
        # An unknown department cannot be assigned. The runtime must refuse the
        # whole plan rather than run the rest and present the gap as a result.
        plan = orchestrator.decompose(
            "look",
            [
                Step(task_id="t1", department="risk_compliance", action="check_drawdown", params={}),
                Step(task_id="t2", department="no_such_department", action="act", params={}),
            ],
        )
        assert plan.unassignable, "the fixture must produce unassignable work"
        bus = stub_bus(lambda q: SimpleNamespace(allowed=True, value="ok"))
        with pytest.raises(runtime.OrchestrationRefused, match="unassignable"):
            runtime.execute(plan, tool_bus=bus, agent_bus=_Bus(), operator="op-1")
        assert bus.calls == []  # nothing ran


class TestStepOutcomes:
    def test_a_refused_tool_is_a_failure_not_a_success(self, stub_bus):
        stub_bus(lambda q: SimpleNamespace(allowed=False, value=None))
        report = _run()
        assert report["errors"] == {"tool-1": "tool_refused"}
        assert "tool-1" not in report["results"]  # a refusal yields no result at all

    def test_a_tool_that_raises_is_reported_by_its_exception_name(self, stub_bus):
        def boom(_qualified):
            raise RuntimeError("upstream fell over")

        stub_bus(boom)
        report = _run()
        assert report["errors"]["tool-1"] == "RuntimeError: upstream fell over"

    def test_a_successful_tool_returns_its_value(self, stub_bus):
        stub_bus(lambda q: SimpleNamespace(allowed=True, value={"rows": 3}))
        report = _run()
        assert report["errors"] == {}
        assert report["read_only_enforced"] is True

    def test_a_step_that_runs_past_the_deadline_is_timed_out(self, stub_bus):
        def slow(_qualified):
            time.sleep(1.2)
            return SimpleNamespace(allowed=True, value="late")

        stub_bus(slow)
        report = _run(deadline_s=0.5)
        assert report["errors"] == {"tool-1": "deadline_exhausted"}

    def test_a_full_read_pool_is_reported_as_capacity_not_as_a_result(self, stub_bus, monkeypatch):
        stub_bus(lambda q: SimpleNamespace(allowed=True, value="x"))

        class FullPool:
            def submit(self, _fn):
                raise ReadCapacityFull("no free read slots")

        monkeypatch.setattr(runtime, "_READ_POOL", FullPool())
        report = _run()
        assert report["errors"] == {"tool-1": "agent_capacity_full"}
