"""§4.12 durable task execution: checkpoints, idempotency, retry, escalation, cancel."""

from __future__ import annotations

import pytest

from ai.jobs.durable import (
    CANCELLED,
    ESCALATED,
    FAILED,
    SUCCEEDED,
    DurableTaskRunner,
    DurableTaskStore,
    PermanentStepError,
    RetryPolicy,
    StepResult,
    StepSpec,
    TaskRefused,
    TaskSpec,
    TransientStepError,
)


class _Crash(BaseException):
    """Simulates the process dying: not an Exception, so nothing classifies it."""


def _store(tmp_path):
    return DurableTaskStore(str(tmp_path / "tasks.sqlite3"))


def _runner(store, **kw):
    return DurableTaskRunner(store, sleep=lambda _s: None, **kw)


def test_crash_and_resume_skips_completed_steps(tmp_path):
    calls: list[str] = []
    crash = {"on": True}

    def step(name):
        def fn(ctx):
            calls.append(name)
            if name == "c" and crash["on"]:
                raise _Crash()
            return {"v": name}

        return fn

    spec = TaskSpec(
        "t", [StepSpec(n, step(n), depends_on=(p,) if p else ()) for n, p in [("a", ""), ("b", "a"), ("c", "b")]], "ops"
    )
    store = _store(tmp_path)
    tid = _runner(store).submit(spec)
    with pytest.raises(_Crash):
        _runner(store).run(tid, spec)
    assert calls == ["a", "b", "c"]
    crash["on"] = False
    out = _runner(DurableTaskStore(str(tmp_path / "tasks.sqlite3"))).run(tid, spec)  # fresh instances
    assert out.state == SUCCEEDED
    assert calls == ["a", "b", "c", "c"]  # a and b never re-executed
    assert out.outputs == {"a": {"v": "a"}, "b": {"v": "b"}, "c": {"v": "c"}}
    events = [h["event"] for h in store.history(tid)]
    assert "resumed_after_interrupt" in events and events.count("step_skipped_idempotent") == 2


def test_idempotent_step_not_reexecuted_across_tasks(tmp_path):
    n = {"calls": 0}

    def side_effect(ctx):
        n["calls"] += 1
        return "sent"

    store = _store(tmp_path)
    r = _runner(store)
    spec = TaskSpec("t", [StepSpec("notify", side_effect, idempotency_key="notify:order-42")], "ops")
    r.run(r.submit(spec), spec)
    r.run(r.submit(spec), spec)
    assert n["calls"] == 1


def test_transient_failure_retried_with_backoff(tmp_path):
    delays: list[float] = []
    seen = {"n": 0}

    def flaky(ctx):
        seen["n"] += 1
        if seen["n"] < 3:
            raise TransientStepError("upstream 503")
        return 1

    store = _store(tmp_path)
    r = DurableTaskRunner(store, sleep=delays.append)
    spec = TaskSpec("t", [StepSpec("s", flaky)], "ops", retry=RetryPolicy(max_attempts=5, base_delay_s=1))
    assert r.run(r.submit(spec), spec).state == SUCCEEDED
    assert delays == [1, 2]


def test_permanent_failure_not_retried(tmp_path):
    seen = {"n": 0}

    def bad(ctx):
        seen["n"] += 1
        raise PermanentStepError("schema invalid")

    store = _store(tmp_path)
    r = _runner(store)
    spec = TaskSpec("t", [StepSpec("s", bad)], "ops", retry=RetryPolicy(max_attempts=5))
    out = r.run(r.submit(spec), spec)
    assert out.state == FAILED and "permanent" in out.reason
    assert seen["n"] == 1


def test_deadline_breach_escalates_not_fails(tmp_path):
    t = {"now": 1000.0}

    def slow(ctx):
        t["now"] += 100

    store = _store(tmp_path)
    r = _runner(store, clock=lambda: t["now"])
    spec = TaskSpec("t", [StepSpec("a", slow), StepSpec("b", slow)], "ops", max_duration_s=50)
    tid = r.submit(spec)
    out = r.run(tid, spec)
    assert out.state == ESCALATED and "max duration" in out.reason
    assert list(out.outputs) == ["a"]
    r.resolve_escalation(tid, by="human-reviewer", resume=False, reason="too slow")
    assert store.task(tid)["state"] == FAILED


def test_cost_budget_breach_escalates(tmp_path):
    store = _store(tmp_path)
    r = _runner(store)
    spec = TaskSpec(
        "t",
        [StepSpec("a", lambda c: StepResult(1, cost=6)), StepSpec("b", lambda c: StepResult(2, cost=6))],
        "ops",
        max_cost=5,
    )
    out = r.run(r.submit(spec), spec)
    assert out.state == ESCALATED and "budget" in out.reason


def test_cancellation_stops_further_steps(tmp_path):
    store = _store(tmp_path)
    r = _runner(store)
    ran: list[str] = []
    holder: dict[str, str] = {}

    def first(ctx):
        ran.append("a")
        r.cancel(holder["tid"], by="ops", reason="no longer needed")
        return 1

    spec = TaskSpec("t", [StepSpec("a", first), StepSpec("b", lambda c: ran.append("b"))], "ops")
    holder["tid"] = r.submit(spec)
    out = r.run(holder["tid"], spec)
    assert out.state == CANCELLED and ran == ["a"]
    assert r.run(holder["tid"], spec).state == CANCELLED and ran == ["a"]


def test_dependency_order_and_cycle_refused(tmp_path):
    store = _store(tmp_path)
    r = _runner(store)
    order: list[str] = []
    spec = TaskSpec(
        "t",
        [
            StepSpec("c", lambda x: order.append("c"), depends_on=("a", "b")),
            StepSpec("b", lambda x: order.append("b"), depends_on=("a",)),
            StepSpec("a", lambda x: order.append("a")),
        ],
        "ops",
    )
    r.run(r.submit(spec), spec)
    assert order == ["a", "b", "c"]
    with pytest.raises(TaskRefused):
        r.submit(TaskSpec("x", [StepSpec("p", lambda x: 1, ("q",)), StepSpec("q", lambda x: 1, ("p",))], "ops"))


def test_tasks_in_states_lists_only_the_requested_states(tmp_path):
    store = _store(tmp_path)
    store.create_task("a", TaskSpec("ja", [], "ops"))
    store.create_task("b", TaskSpec("jb", [], "ops"))
    store.transition("b", "running")
    store.transition("b", FAILED, reason="x")
    assert [t["task_id"] for t in store.tasks_in_states(("pending",))] == ["a"]
    assert [t["task_id"] for t in store.tasks_in_states((FAILED, "pending"))] == ["a", "b"]
    assert store.tasks_in_states(()) == []
    with pytest.raises(TaskRefused):
        store.tasks_in_states(("bogus",))
