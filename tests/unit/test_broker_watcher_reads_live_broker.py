"""The broker watcher reads the live broker, so a connected venue is not an alarm.

Before this fix it asked for the status with no broker, which is always
"unavailable", so a connected broker raised a critical alarm on every run.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from ai.awareness import watchers
from ai.departments import markets_execution


class _Broker:
    def __init__(self, connected: bool) -> None:
        self._connected = connected

    def is_connected(self) -> bool:
        return self._connected


@pytest.fixture
def live(monkeypatch):
    def set_broker(broker):
        # core.app_state the attribute is the AppState instance; the module is in sys.modules.
        module = sys.modules["core.app_state"]
        monkeypatch.setattr(module, "app_state", SimpleNamespace(broker=broker))

    return set_broker


def test_a_connected_broker_is_not_an_alarm(live):
    live(_Broker(connected=True))
    assert watchers._watch_broker_connection() is None


def test_a_disconnected_broker_is_an_alarm(live):
    live(_Broker(connected=False))
    obs = watchers._watch_broker_connection()
    assert obs is not None and obs.trigger == "broker_unavailable" and obs.severity == "critical"


def test_no_broker_configured_still_raises(live):
    live(None)
    obs = watchers._watch_broker_connection()
    assert obs is not None and obs.trigger == "broker_unavailable"


def test_the_status_is_asked_with_the_live_broker(monkeypatch, live):
    broker = _Broker(connected=True)
    live(broker)
    seen = {}

    def fake_status(**kwargs):
        seen.update(kwargs)
        return {"available": True, "connected": True}

    monkeypatch.setattr(markets_execution, "query_broker_status", fake_status)
    assert watchers._watch_broker_connection() is None
    assert seen["broker"] is broker
