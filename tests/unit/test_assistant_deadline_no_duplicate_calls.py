from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.assistant import agentic
from ai.agent import loop as loop_module


class Agent:
    last_error = None

    def __init__(self):
        self.calls = 0
        self.remembered = []

    async def chat(self, *args, **kwargs):
        self.calls += 1
        return "extra generation"

    def remember_exchange(self, *args, **kwargs):
        self.remembered.append(args)


@pytest.mark.asyncio
async def test_planner_timeout_cancels_scheduled_model_and_never_generates_another_answer(
    monkeypatch,
):
    cancelled = []
    waits = []

    class ExpiredFuture:
        def result(self, *, timeout):
            waits.append(timeout)
            raise TimeoutError("model wait expired")

        def cancel(self):
            cancelled.append(True)

    def schedule(coro, loop):
        coro.close()
        return ExpiredFuture()

    monkeypatch.setattr(agentic.asyncio, "run_coroutine_threadsafe", schedule)
    monkeypatch.setattr(loop_module, "_platform_context", lambda goal: "")
    monkeypatch.setattr(loop_module, "_remember", lambda run: None)
    agent = Agent()
    with pytest.raises(TimeoutError):
        await agentic.converse_with_tools(
            agent, "hello", (), SimpleNamespace(subject="alice"), bus=object(), timeout_s=0.5
        )
    assert cancelled == [True]
    assert 0 < waits[0] <= 0.5
    assert agent.calls == 0
    assert agent.remembered == []


@pytest.mark.asyncio
async def test_exhausted_loop_does_not_start_final_model_generation(monkeypatch):
    monkeypatch.setattr(
        loop_module,
        "run_loop",
        lambda **kwargs: SimpleNamespace(
            stopped_reason="time_budget_exhausted", observations=[], steps=[]
        ),
    )
    agent = Agent()
    with pytest.raises(TimeoutError):
        await agentic.converse_with_tools(
            agent, "hello", (), SimpleNamespace(subject="alice"), bus=object(), timeout_s=0.5
        )
    assert agent.calls == 0
    assert agent.remembered == []


@pytest.mark.asyncio
async def test_route_cancellation_cancels_inflight_async_model_waiter(monkeypatch):
    import asyncio

    entered = asyncio.Event()
    cancelled = asyncio.Event()
    release = asyncio.Event()

    class SlowAgent(Agent):
        async def chat(self, *args, **kwargs):
            self.calls += 1
            entered.set()
            try:
                await release.wait()
                return "late answer"
            except asyncio.CancelledError:
                cancelled.set()
                raise

    monkeypatch.setattr(loop_module, "_platform_context", lambda goal: "")
    monkeypatch.setattr(loop_module, "_remember", lambda run: None)
    agent = SlowAgent()
    turn = asyncio.create_task(
        agentic.converse_with_tools(
            agent, "hello", (), SimpleNamespace(subject="alice"), bus=object(), timeout_s=1
        )
    )
    try:
        await asyncio.wait_for(entered.wait(), timeout=1)
        turn.cancel()
        with pytest.raises(asyncio.CancelledError):
            await turn
        await asyncio.wait_for(cancelled.wait(), timeout=0.2)
        assert agent.calls == 1
        assert agent.remembered == []
    finally:
        release.set()
        await asyncio.sleep(0)
