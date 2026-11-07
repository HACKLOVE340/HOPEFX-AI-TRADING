"""A durable audit sink that is installed and failing raises an alarm.

This is the `ai-audit` dossier's remainder, in its own words: *nothing yet alarms
on a sink that is installed and failing*. `sink_health()` already said
`unhealthy`, which is a fact a reader learns only by asking. The dossier's point
was that nobody asks — the same shape as the audit trail that was a 500-row ring
buffer while the documentation promised a regulatory record.

So the failure now alarms:

* **once per episode**, on the transition into failure. An alarm that repeats with
  every request is one people mute, and a muted alarm is a second dead control;
* **through hooks**, so a deployment can point it at a pager, and the default is a
  CRITICAL log that a log-based alert can match;
* **without ever failing the audited call**. A hook that raises is caught: an
  alarm that can take down the thing it watches is worse than none;
* **and it clears** when a write is acknowledged, so `alerting` is a fact about
  the writer now rather than a history of one bad afternoon.
"""

from __future__ import annotations

import logging

import pytest

from ai.gateway import audit

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean():
    audit.reset_for_testing()
    audit.clear_alarms_for_testing()
    yield
    audit.reset_for_testing()
    audit.clear_alarms_for_testing()


def _entry(**over):
    entry = {
        "correlation_id": "corr-1",
        "operator": "op",
        "role": "trader",
        "model": "m",
        "at": "2026-11-04T00:00:00+00:00",
        "impact": "low",
    }
    entry.update(over)
    return entry


def test_a_failing_sink_alarms_once_per_episode():
    fired: list[dict] = []
    audit.register_alarm(fired.append)
    audit.set_durable_sink(lambda entry: False)

    for _ in range(3):
        audit._write_durable(_entry())

    assert len(fired) == 1, "the alarm repeated; a repeating alarm is one people mute"
    assert fired[0]["reason"] == "not_acknowledged"
    assert audit.sink_health()["alerting"] is True
    assert audit.sink_health()["consecutive_failures"] == 3


def test_the_alarm_logs_at_critical(caplog):
    audit.set_durable_sink(lambda entry: False)
    with caplog.at_level(logging.CRITICAL, logger="ai.gateway.audit"):
        audit._write_durable(_entry())
    assert any(r.levelno == logging.CRITICAL for r in caplog.records), (
        "the sink failed and nothing at CRITICAL was logged — a log-based alert cannot fire"
    )


def test_a_raised_sink_alarms_as_a_sink_error():
    fired: list[dict] = []
    audit.register_alarm(fired.append)

    def _boom(entry):
        raise RuntimeError("database is down")

    audit.set_durable_sink(_boom)
    audit._write_durable(_entry())

    assert len(fired) == 1
    assert fired[0]["reason"] == "sink_error"
    assert audit.sink_health()["last_failure"] == "sink_error"


def test_an_acknowledged_write_clears_the_alarm_and_the_next_failure_is_a_new_episode():
    fired: list[dict] = []
    audit.register_alarm(fired.append)
    mode = {"ok": False}
    audit.set_durable_sink(lambda entry: mode["ok"])

    audit._write_durable(_entry())
    assert audit.sink_health()["alerting"] is True

    mode["ok"] = True
    audit._write_durable(_entry())
    assert audit.sink_health()["alerting"] is False
    assert audit.sink_health()["consecutive_failures"] == 0

    mode["ok"] = False
    audit._write_durable(_entry())
    assert len(fired) == 2, "the second episode did not alarm — the alarm is stuck in the first"


def test_a_hook_that_raises_does_not_break_the_write_path(caplog):
    def _bad_hook(payload):
        raise RuntimeError("pager is down")

    audit.register_alarm(_bad_hook)
    audit.set_durable_sink(lambda entry: False)

    assert audit._write_durable(_entry()) is False, "the audit write result changed because an alarm hook raised"
    assert audit.sink_health()["alerting"] is True


def test_no_sink_configured_is_also_an_alarm():
    """An uninstalled sink is a failing sink. Both mean the trail is not durable."""
    fired: list[dict] = []
    audit.register_alarm(fired.append)

    audit._write_durable(_entry())

    assert fired and fired[0]["reason"] == "sink_not_configured"
    assert audit.sink_health()["alerting"] is True


def test_the_threshold_is_honoured(monkeypatch):
    """A deployment with a flaky writer can require two failures before paging."""
    import importlib

    monkeypatch.setenv("AUDIT_ALARM_AFTER_FAILURES", "3")
    reloaded = importlib.reload(audit)
    try:
        fired: list[dict] = []
        reloaded.register_alarm(fired.append)
        reloaded.set_durable_sink(lambda entry: False)

        reloaded._write_durable(_entry())
        reloaded._write_durable(_entry())
        assert fired == [], "the alarm fired before its threshold"

        reloaded._write_durable(_entry())
        assert len(fired) == 1
    finally:
        monkeypatch.undo()
        importlib.reload(audit)


def test_installing_a_new_sink_does_not_inherit_the_previous_alarm():
    audit.set_durable_sink(lambda entry: False)
    audit._write_durable(_entry())
    assert audit.sink_health()["alerting"] is True

    audit.set_durable_sink(lambda entry: True)

    state = audit.alarm_state()
    assert state["alerting"] is False
    assert state["consecutive_failures"] == 0
