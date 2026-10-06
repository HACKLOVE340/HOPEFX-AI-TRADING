"""A failed operational sweep reaches a bounded, system-scoped activity notice."""

import asyncio
from types import SimpleNamespace

import pytest

from ai.bus.agent_bus import AgentBus

pytestmark = pytest.mark.unit


def test_failed_sweep_is_delivered_once_outside_the_bus_callback():
    from ai.bus.health_failure import create_health_failure_notice

    notices = []
    runtime = create_health_failure_notice(AgentBus(), notices.append, max_queued=2)
    runtime.publish("system_ops", "stopped")
    assert notices == []
    assert runtime.drain() == 1
    assert notices == ["AI health sweep stopped for system_ops; review the sweep log"]
    assert runtime.drain() == 0


def test_notice_queue_is_bounded_and_does_not_echo_untrusted_reason():
    from ai.bus.health_failure import create_health_failure_notice

    notices = []
    runtime = create_health_failure_notice(AgentBus(), notices.append, max_queued=1)
    runtime.publish("system_ops", "<script>secret</script>")
    runtime.publish("research", "raised")
    assert runtime.drain() == 1
    assert len(notices) == 1
    assert "secret" not in notices[0]
    assert runtime.registry.failures()


def test_foreign_operator_cannot_feed_system_trigger_and_close_unsubscribes():
    from ai.bus.health_failure import create_health_failure_notice
    from ai.hub.contracts import AgentMessage

    bus = AgentBus()
    notices = []
    runtime = create_health_failure_notice(bus, notices.append)
    bus.publish(
        AgentMessage(task_id="foreign", sender="x", recipient="health.sweep.failed"),
        operator="other",
    )
    assert runtime.drain() == 0
    assert bus.subscriber_count(operator="system") == 1
    runtime.close()
    assert bus.subscriber_count(operator="system") == 0
    runtime.publish("system_ops", "stopped")
    assert runtime.drain() == 0
    assert notices == []


@pytest.mark.asyncio
async def test_late_agent_bus_receives_failures_and_sweep_keeps_running(monkeypatch):
    from ai.agent import sweep
    from api import admin
    from core.startup_factories import init_ai_agent_sweep

    notices = []
    monkeypatch.setenv("AI_AGENT_SWEEP_INTERVAL_S", "0.01")
    monkeypatch.setattr(admin, "log_activity", notices.append)
    monkeypatch.setattr(
        sweep,
        "run_orchestrated_health_sweep",
        lambda **kwargs: SimpleNamespace(succeeded=False, graph={"failed": 1}),
    )
    state = SimpleNamespace(ai_tool_bus=object(), ai_agent_bus=None, background_tasks=[])
    task = await init_ai_agent_sweep(state)
    try:
        await asyncio.sleep(0.02)
        state.ai_agent_bus = AgentBus()
        await asyncio.sleep(0.05)
        assert any("AI health sweep stopped for orchestrator" in entry for entry in notices)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert state.ai_agent_bus.subscriber_count(operator="system") == 0
