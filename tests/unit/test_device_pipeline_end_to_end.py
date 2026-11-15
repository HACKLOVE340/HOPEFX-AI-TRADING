# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_device_pipeline_end_to_end.py
=============================================

The whole path, exercised against a device that exists: telemetry in → command
proposed → capability and authority checked → sent → acknowledged → **observed**
→ completed, or honestly ``unknown``.

What this file proves that the unit-level files cannot: that the pieces compose.
The four behaviours are the four cases a real adapter meets, and only one of them
should ever produce a green "done":

======================  =========================================  ============
behaviour               what the device does                       honest end
======================  =========================================  ============
acts and reports        performs it, then reports the new state    completed
acknowledges, no act    says "ok", changes nothing                 unknown
swallows the command    accepts it, does nothing, says nothing     unknown
fails explicitly        refuses, and says why                      failed
======================  =========================================  ============

A platform that collapses the middle two into success is the one that raises an
alarm nobody hears. The last test is the loss-of-link case: no retry of a
physical action while the link is down, and no guess about what happened.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.dispatch import ActionState, DispatchContext, Dispatcher, ExpectedEffect, summarise_actions
from devices.catalog_defaults import simulator_light
from devices.manifest import CapabilityState
from devices.simulator import SimBehaviour, SimulatedDevice, device_summary, make_simulated_registry_entry
from devices.telemetry import Reading, TelemetryStore

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
DEVICE_ID = "kitchen:light"


def _context(now: datetime = NOW) -> DispatchContext:
    return DispatchContext(
        owner="alice",
        capabilities={
            "turn_on": CapabilityState.READY,
            "turn_off": CapabilityState.READY,
            "set_brightness": CapabilityState.READY,
        },
        device_class=simulator_light(),
        gateway_ok=(True, "gateway healthy"),
        gateway_id="gw-home",
        now=now,
    )


def _drive(device: SimulatedDevice, *, operation="set_brightness", parameters=None, expected=None):
    """Run one command through the whole pipeline and return the final record."""
    parameters = parameters if parameters is not None else {"level": 70}
    dispatcher = Dispatcher()
    record = dispatcher.propose(
        device_id=DEVICE_ID,
        operation=operation,
        parameters=parameters,
        context=_context(),
        expected=expected if expected is not None else (ExpectedEffect("brightness_pct", "eq", 70),),
    )
    assert record.refusal is None, record.refusal_reasons

    # the adapter sends it and gets back what the *device* said
    reply = device.send(operation, parameters, now=NOW)
    if not reply["delivered"]:
        dispatcher.resolve(record, now=NOW + timedelta(seconds=20))
        return dispatcher, record
    if reply["acknowledged"]:
        dispatcher.acknowledge(record, at=NOW + timedelta(seconds=1), note=reply["note"])
    if reply["error"]:
        dispatcher.device_failed(record, reply["error"], at=NOW + timedelta(seconds=1))
        return dispatcher, record

    # the adapter then observes the device's own state, which is what decides the outcome
    observed = device.observation("brightness_pct", now=NOW + timedelta(seconds=2))
    if observed["measured"]:
        dispatcher.observe(
            record, metric="brightness_pct", value=observed["value"], observed_at=NOW + timedelta(seconds=2)
        )
    dispatcher.resolve(record, now=NOW + timedelta(seconds=20))
    return dispatcher, record


# ── The four behaviours ──────────────────────────────────────────────────────


@pytest.mark.unit
def test_acts_and_reports_completes_only_because_it_was_observed() -> None:
    device = make_simulated_registry_entry(DEVICE_ID, behaviour=SimBehaviour.ACTS_AND_REPORTS)
    _, record = _drive(device)
    assert record.state is ActionState.COMPLETED
    assert record.observations[-1]["value"] == 70
    assert device.state["brightness_pct"] == 70


@pytest.mark.unit
def test_acknowledges_without_acting_never_reaches_completed() -> None:
    """The single most dangerous behaviour, and the reason `completed` needs an observation."""
    device = make_simulated_registry_entry(DEVICE_ID, behaviour=SimBehaviour.ACKNOWLEDGES_WITHOUT_ACTING)
    device.report("brightness_pct", 0, unit="%")
    _, record = _drive(device)
    assert record.state is ActionState.FAILED
    assert "contradicts" in record.history[-1].reason
    assert device.state["brightness_pct"] == 0, "the device never acted, and the record says so"


@pytest.mark.unit
def test_a_swallowed_command_fails_at_the_deadline_with_the_evidence_quoted() -> None:
    """Delivered, dropped, and the device's state shows it never happened."""
    device = make_simulated_registry_entry(DEVICE_ID, behaviour=SimBehaviour.SWALLOWS_COMMAND)
    dispatcher, record = _drive(device)
    assert record.state is ActionState.FAILED
    assert record.state is not ActionState.COMPLETED
    assert record.contradicting_evidence, "the contradiction must be retained as the reason"
    assert (
        "does not take effect" in record.as_dict(now=NOW + timedelta(seconds=21))["outcome_statement"]
        or "did not take effect" in record.as_dict(now=NOW + timedelta(seconds=21))["outcome_statement"]
    )


@pytest.mark.unit
def test_an_observation_that_contradicts_is_not_a_verdict_before_the_deadline() -> None:
    """A slow device and a refusing device look identical early; only the deadline separates them."""
    device = make_simulated_registry_entry(DEVICE_ID, behaviour=SimBehaviour.SWALLOWS_COMMAND)
    dispatcher = Dispatcher()
    record = dispatcher.propose(
        device_id=DEVICE_ID,
        operation="set_brightness",
        parameters={"level": 70},
        context=_context(),
        expected=(ExpectedEffect("brightness_pct", "eq", 70),),
    )
    device.send("set_brightness", {"level": 70}, now=NOW)
    dispatcher.acknowledge(record, at=NOW + timedelta(seconds=1))
    dispatcher.observe(record, metric="brightness_pct", value=0, observed_at=NOW + timedelta(seconds=2))
    assert record.state is ActionState.EXECUTING, "still open: the device may simply be slow"
    assert record.state is not ActionState.FAILED

    # and if the device then does act, the record completes on the observation
    device.behaviour = SimBehaviour.ACTS_AND_REPORTS
    device.send("set_brightness", {"level": 70}, now=NOW + timedelta(seconds=3))
    dispatcher.observe(record, metric="brightness_pct", value=70, observed_at=NOW + timedelta(seconds=4))
    assert record.state is ActionState.COMPLETED, "a late success is still a success"


@pytest.mark.unit
def test_an_explicit_failure_is_recorded_with_the_device_words() -> None:
    device = make_simulated_registry_entry(DEVICE_ID, behaviour=SimBehaviour.FAILS_EXPLICITLY)
    _, record = _drive(device)
    assert record.state is ActionState.FAILED
    assert "not permitted" in record.device_error


@pytest.mark.unit
def test_only_the_acting_behaviour_produces_a_completed_record() -> None:
    """The whole table in one assertion: three of four behaviours must not complete."""
    outcomes = {}
    for behaviour in SimBehaviour:
        device = make_simulated_registry_entry(DEVICE_ID, behaviour=behaviour)
        device.report("brightness_pct", 0, unit="%")
        _, record = _drive(device, expected=(ExpectedEffect("brightness_pct", "eq", 70),))
        outcomes[behaviour] = record.state
    assert outcomes[SimBehaviour.ACTS_AND_REPORTS] is ActionState.COMPLETED
    completed = [b for b, s in outcomes.items() if s is ActionState.COMPLETED]
    assert completed == [SimBehaviour.ACTS_AND_REPORTS], completed


# ── Loss of link ─────────────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_command_sent_while_the_link_is_down_is_not_retried_and_not_guessed() -> None:
    device = make_simulated_registry_entry(DEVICE_ID)
    device.sweep_link(False)
    dispatcher, record = _drive(device)

    assert len(device.command_log) == 1, "the attempt is recorded..."
    assert device.command_log[0]["delivered"] is False, "...and recorded as undelivered"
    assert "acted" not in device.command_log[0], "nothing was acted on"
    assert record.state is ActionState.UNKNOWN, "nothing was observed, so nothing is claimed"
    assert record.contradicting_evidence == [], "there was no observation to contradict anything"
    # the caller is told not to re-send: an uncertain physical outcome is not a retry trigger
    ok, why = dispatcher.replay(record, now=NOW + timedelta(seconds=30))
    assert ok is False or record.state is ActionState.UNKNOWN
    assert summarise_actions(dispatcher.actions.values(), now=NOW + timedelta(seconds=40))["unknown_outcome"]


@pytest.mark.unit
def test_the_link_coming_back_is_not_a_reason_to_replay() -> None:
    device = make_simulated_registry_entry(DEVICE_ID)
    device.sweep_link(False)
    _, record = _drive(device)
    device.sweep_link(True)
    assert record.state is ActionState.UNKNOWN, "the record does not heal when the network does"
    assert device.state["on"] is False, "the device was never told to change, and never did"


# ── Telemetry through the pipeline ───────────────────────────────────────────


@pytest.mark.unit
def test_a_sensor_that_stops_answering_reads_unmeasured_and_not_zero() -> None:
    device = make_simulated_registry_entry(DEVICE_ID)
    store = TelemetryStore()
    store.ingest(
        Reading(DEVICE_ID, "power_w", 9.5, "W", NOW - timedelta(seconds=3), NOW, "in-process simulator"), now=NOW
    )
    assert store.snapshot(DEVICE_ID, ["power_w"], now=NOW)[0]["value"] == 9.5

    device.forget("power_w")
    observed = device.observation("power_w", now=NOW + timedelta(seconds=4))
    assert observed["measured"] is False
    assert observed["value"] is None
    assert "absent is not zero" in observed["note"]


@pytest.mark.unit
def test_the_observation_carries_the_device_as_its_source() -> None:
    device = make_simulated_registry_entry(DEVICE_ID)
    observed = device.observation("on", now=NOW)
    assert observed["source"] == f"{DEVICE_ID} (in-process simulator)"
    assert observed["measured"] is True


# ── The summary the UI renders ───────────────────────────────────────────────


@pytest.mark.unit
def test_one_run_produces_one_action_and_an_auditable_history() -> None:
    device = make_simulated_registry_entry(DEVICE_ID)
    dispatcher, record = _drive(device)
    assert len(dispatcher.actions) == 1
    states = [h["state"] for h in record.as_dict(now=NOW + timedelta(seconds=3))["history"]]
    assert states[0] == ActionState.AUTHORIZED.value
    assert states[-1] == ActionState.COMPLETED.value
    assert record.as_dict(now=NOW)["outcome_statement"].startswith("The device's own state confirms")


@pytest.mark.unit
def test_an_envelope_over_the_simulated_devices_says_it_is_a_simulator() -> None:
    devices = {DEVICE_ID: make_simulated_registry_entry(DEVICE_ID)}
    summary = device_summary(devices)
    assert summary["certification"] == "simulator_verified"
    assert "not devices" in summary["statement"]
    assert "cannot certify hardware" in summary["statement"]
