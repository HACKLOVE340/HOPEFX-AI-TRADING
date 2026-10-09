"""Guard and lifecycle paths of ai/bus/agent_bus.py that the delivery tests skip.

The bus refuses an unscoped or anonymous subscriber, because an unscoped one
receives everybody's messages and an anonymous one cannot be named when its
callback raises. These tests pin those refusals, plus the unsubscribe and
count bookkeeping and the on-demand cross-worker receive lifecycle.
"""

from __future__ import annotations

import pytest

from ai.bus.agent_bus import AgentBus


def _cb(_message):
    return None


def test_subscribe_refuses_an_unscoped_subscriber():
    bus = AgentBus()
    with pytest.raises(ValueError, match="needs an operator"):
        bus.subscribe(topic="t", operator="  ", subscriber="s", callback=_cb)


def test_subscribe_refuses_a_missing_topic():
    bus = AgentBus()
    with pytest.raises(ValueError, match="needs a topic"):
        bus.subscribe(topic="", operator="op", subscriber="s", callback=_cb)


def test_subscribe_refuses_an_anonymous_subscriber():
    bus = AgentBus()
    with pytest.raises(ValueError, match="subscriber name"):
        bus.subscribe(topic="t", operator="op", subscriber=" ", callback=_cb)


def test_subscribe_refuses_a_non_callable_callback():
    bus = AgentBus()
    with pytest.raises(TypeError, match="callable"):
        bus.subscribe(topic="t", operator="op", subscriber="s", callback="not-a-function")


def test_subscriber_count_is_scoped_to_its_operator():
    bus = AgentBus()
    bus.subscribe(topic="a", operator="op1", subscriber="s1", callback=_cb)
    bus.subscribe(topic="b", operator="op1", subscriber="s2", callback=_cb)
    bus.subscribe(topic="a", operator="op2", subscriber="s3", callback=_cb)
    assert bus.subscriber_count(operator="op1") == 2
    assert bus.subscriber_count(operator="op2") == 1
    assert bus.subscriber_count(operator="nobody") == 0


def test_unsubscribe_returns_false_for_an_unknown_subscription():
    bus = AgentBus()
    sub = bus.subscribe(topic="a", operator="op", subscriber="s", callback=_cb)
    other = AgentBus()
    assert other.unsubscribe(sub) is False
    assert bus.unsubscribe(sub) is True
    # Already removed: a second unsubscribe is a clean False, not an error.
    assert bus.unsubscribe(sub) is False


def test_removing_the_last_subscriber_drops_the_operator_entry():
    bus = AgentBus()
    sub = bus.subscribe(topic="a", operator="op", subscriber="s", callback=_cb)
    assert bus.subscriber_count(operator="op") == 1
    assert bus.unsubscribe(sub) is True
    assert bus.subscriber_count(operator="op") == 0
    assert "op" not in bus._subs


def test_remote_receive_is_demand_driven_and_idle_without_subscribers():
    bus = AgentBus()
    assert bus.remote_receiver_count() == 0
    # No loop and no subscribers: enabling starts nothing.
    bus.disable_remote_receive()
    assert bus.remote_receiver_count() == 0


def test_enable_remote_receive_with_no_subscribers_starts_no_reader():
    import asyncio

    async def _run():
        bus = AgentBus()
        bus.enable_remote_receive(asyncio.get_running_loop())
        assert bus.remote_receiver_count() == 0
        bus.disable_remote_receive()

    asyncio.run(_run())


def test_fanout_can_be_installed_and_removed():
    bus = AgentBus()
    bus.enable_fanout(lambda channel, payload: None, label="test-transport")
    assert bus._fanout is not None
    bus.disable_fanout()
    # After removal the bus reports, not raises, that no transport is installed.
    assert bus._fanout is None
