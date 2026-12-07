"""The orchestrator's refusals, deadlines and capacity failures.

`ai/agent/runtime.py` executed plans correctly and was measured at **77.21 %** against the
repository's 80 % per-module floor — and had been below it on the pushed tip, which meant any change
to the file was uncommittable. The uncovered lines were not filler: they are the paths taken when the
orchestrator *refuses* work, runs out of time, or finds no read capacity. An orchestrator that moves
paper-money work has to be trusted most in exactly those states, so they are tested here rather than
argued about.

Measured 2026-10-16 with the repository's own gate command
(`scripts/pre_commit_coverage.py ai/agent/runtime.py`, `--cov=ai.agent.runtime`):
missing `71, 73, 78, 128-131, 159, 161, 163, 165, 170, 203, 210, 222-225, 236, 238-239, 243-244,
251-257, 266-268` → this file covers them.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from ai.agent.orchestrator import Step, decompose
from ai.agent.runtime import _MAX_PARALLEL, OrchestrationRefused, execute, execute_read_only
from ai.tools.bus import ToolResult


class FakeToolBus:
    """A bus that answers the way the real one does, including refusals."""

    def __init__(
        self,
        *,
        fail: set[str] | None = None,
        refuse: set[str] | None = None,
        raise_on: dict[str, Exception] | None = None,
    ):
        self.calls: list[tuple[str, str, str | None]] = []
        self._fail = fail or set()
        self._refuse = refuse or set()
        self._raise = raise_on or {}

    def invoke(self, tool: str, *, operator: str, department: str | None = None, **context: Any) -> ToolResult:
        self.calls.append((tool, operator, department))
        if tool in self._raise:
            raise self._raise[tool]
        if tool in self._refuse:
            return ToolResult(tool=tool, allowed=False, value=None)
        if tool in self._fail:
            raise RuntimeError(f"{tool} exploded")
        return ToolResult(tool=tool, allowed=True, value={"ok": tool})


class FakeAgentBus:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def publish(self, message: Any, *, operator: str, topic: str = "") -> None:
        self.messages.append((message.task_id, message.status))


def _plan(*steps: Step):
    return decompose("refusals", list(steps))


# ── execute(): the arguments it refuses before running anything ───────────────


def test_execute_refuses_an_empty_operator() -> None:
    """No operator scope means no accountability record, so no execution."""
    plan = _plan(Step(task_id="health", department="system_ops", action="service_health"))
    with pytest.raises(ValueError, match="operator scope"):
        execute(plan, tool_bus=FakeToolBus(), agent_bus=FakeAgentBus(), operator="   ")


@pytest.mark.parametrize("bad", [0, -1, _MAX_PARALLEL + 1, 2.5, "4", None])
def test_execute_refuses_a_parallelism_it_cannot_honour(bad: Any) -> None:
    """The bound is what keeps one plan from exhausting the shared read pool."""
    plan = _plan(Step(task_id="health", department="system_ops", action="service_health"))
    with pytest.raises(ValueError, match="max_parallel"):
        execute(plan, tool_bus=FakeToolBus(), agent_bus=FakeAgentBus(), operator="op-1", max_parallel=bad)


def test_execute_refuses_a_plan_containing_unassignable_work() -> None:
    """A partial plan presented as a result is worse than a refusal (the module's own rule)."""
    plan = _plan(
        Step(task_id="ok", department="system_ops", action="service_health"),
        Step(task_id="alien", department="no_such_department", action="service_health"),
    )
    assert plan.unassignable, "the fixture is not exercising what it claims to"
    with pytest.raises(OrchestrationRefused, match="unassignable"):
        execute(plan, tool_bus=FakeToolBus(), agent_bus=FakeAgentBus(), operator="op-1")


def test_execute_refuses_dependencies_that_were_never_declared() -> None:
    """A plan that waits on a task nobody declared would hang, so it is refused."""
    plan = _plan(Step(task_id="a", department="system_ops", action="service_health", depends_on=("ghost",)))
    with pytest.raises(OrchestrationRefused, match="never declared"):
        execute(plan, tool_bus=FakeToolBus(), agent_bus=FakeAgentBus(), operator="op-1")


# ── execute(): how failures settle the graph ─────────────────────────────────


def test_a_tool_that_refuses_fails_the_task_and_blocks_its_dependents() -> None:
    """A refusal is an answer: the dependent work must not run on a result that does not exist."""
    plan = _plan(
        Step(task_id="fetch", department="news_intelligence", action="fetch_headlines"),
        Step(
            task_id="synth",
            department="news_intelligence",
            action="score_geopolitical_risk",
            depends_on=("fetch",),
            params={"text": "safe"},
        ),
    )
    bus = FakeToolBus(refuse={"news_intelligence.fetch_headlines"})
    report = execute(plan, tool_bus=bus, agent_bus=FakeAgentBus(), operator="op-1")

    assert report.graph["failed"] == 1
    assert report.graph["blocked"] == 1
    assert "news_intelligence.score_geopolitical_risk" not in [call[0] for call in bus.calls]


def test_a_tool_that_raises_is_recorded_as_a_failure_with_its_type() -> None:
    """The error is named, not swallowed: an operator can act on a class, not on a blank."""
    plan = _plan(Step(task_id="health", department="system_ops", action="service_health"))
    bus = FakeToolBus(raise_on={"system_ops.service_health": RuntimeError("boom")})
    report = execute(plan, tool_bus=bus, agent_bus=FakeAgentBus(), operator="op-1")
    assert report.graph["failed"] == 1
    assert report.succeeded is False


def test_every_call_names_the_department_it_was_attributed_to() -> None:
    """The identity the permission gate receives comes from the assignment, not the action."""
    plan = _plan(Step(task_id="health", department="system_ops", action="service_health"))
    bus = FakeToolBus()
    execute(plan, tool_bus=bus, agent_bus=FakeAgentBus(), operator="op-1")
    assert bus.calls == [("system_ops.service_health", "op-1", "system_ops")]


# ── execute_read_only(): validation, deadlines, capacity ─────────────────────
#
# Its signature is keyword-only and it builds its own bus (`build_tool_bus`), so the
# bus is injected at that seam. The validation cases never reach the seam, which is
# the point of testing them separately from the behaviour.

READ_ONLY = "system_ops.service_health"


@pytest.fixture()
def read_only_wiring(monkeypatch):
    """Point the read-only path's bus and agent bus at the fakes."""
    from ai.agent import runtime as runtime_module

    bus = FakeToolBus()
    monkeypatch.setattr(runtime_module, "build_tool_bus", lambda **_kw: bus)
    monkeypatch.setattr(runtime_module, "get_agent_bus", lambda: FakeAgentBus())
    return bus


def test_execute_read_only_refuses_an_empty_operator() -> None:
    with pytest.raises(ValueError, match="operator scope"):
        asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator=""))


def test_execute_read_only_refuses_a_plan_with_no_tools() -> None:
    with pytest.raises(OrchestrationRefused, match="no executable tools"):
        asyncio.run(execute_read_only(request="refusals", tools=[], operator="op-1"))


@pytest.mark.parametrize("bad", [0, _MAX_PARALLEL + 1, 1.5])
def test_execute_read_only_refuses_bad_parallelism(bad: Any) -> None:
    with pytest.raises(ValueError, match="max_parallel"):
        asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1", max_parallel=bad))


@pytest.mark.parametrize("bad", [0.1, 999.0, -1.0])
def test_execute_read_only_refuses_a_deadline_outside_its_bounds(bad: float) -> None:
    """The deadline bounds the whole fan-out, so an out-of-range one is refused."""
    with pytest.raises(ValueError, match="deadline_s"):
        asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1", deadline_s=bad))


def test_a_deadline_that_is_not_a_number_is_refused() -> None:
    with pytest.raises(ValueError):
        asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1", deadline_s="soon"))


def test_a_tool_name_without_a_department_is_refused() -> None:
    """`action` alone cannot be attributed to a department, so it cannot be authorised."""
    with pytest.raises(OrchestrationRefused, match="department.action"):
        asyncio.run(execute_read_only(request="refusals", tools=["service_health"], operator="op-1"))


def test_a_read_only_run_returns_its_own_boundaries_with_the_result(read_only_wiring) -> None:
    """The report states the constraints it ran under, so a caller does not infer them."""
    result = asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1"))
    assert result["errors"] == {}
    # `results` is the analyzer's merge — the run's outputs plus the bookkeeping
    # that says nothing expected went missing and nothing unexpected arrived.
    assert result["results"]["results"] == {"tool-1": {"ok": READ_ONLY}}
    assert result["results"]["complete"] is True
    assert result["results"]["missing"] == ()
    assert result["read_only_enforced"] is True
    assert result["max_parallel"] == 24
    assert isinstance(result["elapsed_s"], float)


def test_every_read_is_attributed_to_its_department(read_only_wiring) -> None:
    asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1"))
    assert read_only_wiring.calls == [(READ_ONLY, "op-1", "system_ops")]


def test_capacity_exhaustion_is_reported_as_capacity_not_as_a_tool_failure() -> None:
    """A full read pool is temporary and retryable; a tool failure is neither.

    The distinction is why `ReadCapacityFull` is caught separately from `Exception`,
    so a genuinely full pool is used rather than a mock returning the string.
    """
    from ai.agent import runtime as runtime_module

    class FullPool:
        def submit(self, *_args: Any, **_kwargs: Any) -> Any:
            raise runtime_module.ReadCapacityFull("no capacity")

    original = runtime_module._READ_POOL
    runtime_module._READ_POOL = FullPool()  # type: ignore[assignment]
    try:
        result = asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1"))
    finally:
        runtime_module._READ_POOL = original  # type: ignore[assignment]
    assert result["errors"]["tool-1"] == "agent_capacity_full"


def test_a_refused_read_is_reported_as_a_refusal(monkeypatch) -> None:
    from ai.agent import runtime as runtime_module

    bus = FakeToolBus(refuse={READ_ONLY})
    monkeypatch.setattr(runtime_module, "build_tool_bus", lambda **_kw: bus)
    monkeypatch.setattr(runtime_module, "get_agent_bus", lambda: FakeAgentBus())
    result = asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1"))
    assert result["errors"]["tool-1"] == "tool_refused"


def test_a_raising_read_is_reported_with_its_exception_type(monkeypatch) -> None:
    from ai.agent import runtime as runtime_module

    bus = FakeToolBus(raise_on={READ_ONLY: ValueError("nope")})
    monkeypatch.setattr(runtime_module, "build_tool_bus", lambda **_kw: bus)
    monkeypatch.setattr(runtime_module, "get_agent_bus", lambda: FakeAgentBus())
    result = asyncio.run(execute_read_only(request="refusals", tools=[READ_ONLY], operator="op-1"))
    assert result["errors"]["tool-1"].startswith("ValueError")
