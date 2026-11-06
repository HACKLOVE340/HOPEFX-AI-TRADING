# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_device_motion_and_automation.py
===============================================

DEV-014, DEV-015, DEV-016, DEV-017, DEV-018 — the part of the framework that
exists so a request to move a heavy object has a specific answer.

The contract:

    no physical motion is dispatched without a complete safety record; a stop is
    modelled differently from every other command; no schedule replays an access
    or motion action after a restart; and a person's manual control outranks any
    automation.

This file is deliberately hostile to the idea that a simulation can prove a
machine safe, because that is the claim most likely to be made by a system like
this one:

* the simulated rover's motion command is exercised end to end in this
  repository and still refuses, naming **every** missing safety item;
* the same command with a fabricated safety record is *not* enough — the record
  must name an accountable operator and carry evidence;
* a stop is offered where the device documents one and refused where it does
  not, and its completion is never claimed from here;
* a motion automation does not catch up after a restart, while a light
  automation may — and the difference is visible in the log;
* a catch-up beyond the bound is skipped with the lateness quoted, not executed
  late.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.automation import (
    Automation,
    AutomationEngine,
    AutomationState,
    RunOutcome,
    blocked_after_restart_summary,
)
from devices.catalog_defaults import documented_camera, simulator_light, simulator_rover
from devices.dispatch import (
    ActionState,
    DispatchContext,
    Dispatcher,
    ExpectedEffect,
    Refusal,
)
from devices.manifest import Authority, CapabilityState, MotionSafetyRecord
from devices.motion import MotionEnvelope, refusal_for, vehicle_retrieval_workflow

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)


def _light_context(**overrides) -> DispatchContext:
    """A light context: schedules in this file act on a light, so they need a light manifest."""
    base = dict(
        owner="alice",
        capabilities={"turn_on": CapabilityState.READY, "turn_off": CapabilityState.READY},
        device_class=simulator_light(),
        gateway_ok=(True, "gateway healthy"),
        gateway_id="gw-home",
        now=NOW,
    )
    base.update(overrides)
    return DispatchContext(**base)


def _rover_context(**overrides) -> DispatchContext:
    base = dict(
        owner="alice",
        capabilities={"move_forward": CapabilityState.READY, "stop": CapabilityState.READY},
        device_class=simulator_rover(),
        gateway_ok=(True, "gateway healthy"),
        gateway_id="gw-home",
        now=NOW,
    )
    base.update(overrides)
    return DispatchContext(**base)


# ── The motion gate ──────────────────────────────────────────────────────────


@pytest.mark.unit
def test_motion_without_a_safety_record_lists_every_missing_item() -> None:
    dispatcher = Dispatcher()
    record = dispatcher.propose(
        device_id="rover-1",
        operation="move_forward",
        parameters={"distance_m": 1.0, "speed_mps": 0.2},
        context=_rover_context(),
    )
    assert record.refusal is Refusal.MOTION_AUTHORITY_ABSENT
    assert record.state is ActionState.PROPOSED
    joined = " ".join(record.refusal_reasons)
    for needle in (
        "validated device-local controller",
        "operating envelope",
        "supervision policy",
        "tested stop mechanism",
        "named accountable operator",
        "recorded safety evidence",
    ):
        assert needle in joined, needle


@pytest.mark.unit
def test_a_partial_safety_record_names_only_what_is_still_missing() -> None:
    partial = MotionSafetyRecord(
        device_id="rover-1",
        local_controller_validated=True,
        operating_envelope="indoor, flat, 2 m radius",
        evidence=("bench-run-2026-10-13",),
    )
    dispatcher = Dispatcher()
    record = dispatcher.propose(
        device_id="rover-1",
        operation="move_forward",
        parameters={"distance_m": 1.0, "speed_mps": 0.1},
        context=_rover_context(motion=partial),
    )
    assert record.refusal is Refusal.MOTION_AUTHORITY_ABSENT
    joined = " ".join(record.refusal_reasons)
    assert "supervision policy" in joined
    assert "tested stop mechanism" in joined
    assert "accountable operator" in joined
    assert "validated device-local controller" not in joined


@pytest.mark.unit
def test_a_complete_safety_record_permits_the_dispatch_and_nothing_more() -> None:
    """Complete evidence gets the command *sent* — not performed. That still needs an observation."""
    complete = MotionSafetyRecord(
        device_id="rover-1",
        local_controller_validated=True,
        operating_envelope="cordoned 2 m x 2 m floor area, lidar watch",
        supervision_policy="one operator, line of sight, hand on the stop control",
        stop_mechanism_tested=True,
        operator_accountable="alice (superadmin)",
        evidence=("sim://bench-run-2026-10-13", "checklist-dev-015"),
    )
    dispatcher = Dispatcher()
    record = dispatcher.propose(
        device_id="rover-1",
        operation="move_forward",
        parameters={"distance_m": 1.0, "speed_mps": 0.2},
        context=_rover_context(motion=complete),
        expected=(ExpectedEffect("distance_travelled_m", "gte", 1.0),),
    )
    assert record.refusal is None
    assert record.state is ActionState.SENT
    # A short move contradicts the expectation. Under the deadline-ruling contract the
    # record stays open (the rover may still be moving) and the deadline decides.
    dispatcher.observe(record, metric="distance_travelled_m", value=0.0, observed_at=NOW + timedelta(seconds=1))
    assert record.state is ActionState.EXECUTING
    dispatcher.resolve(record, now=NOW + timedelta(seconds=11))
    assert record.state is ActionState.FAILED, "a short move must never read as done"
    assert "still contradicts" in record.history[-1].reason


@pytest.mark.unit
def test_the_simulator_cannot_supply_a_complete_record_by_construction() -> None:
    """A simulator has no operator, so the unattended case cannot be fabricated from it."""
    record = MotionSafetyRecord(device_id="rover-1", local_controller_validated=True, stop_mechanism_tested=True)
    assert record.complete is False
    assert any("accountable operator" in gap for gap in record.missing())


@pytest.mark.unit
def test_there_is_no_raw_motor_fallback_in_the_rover_manifest() -> None:
    rover = simulator_rover()
    names = {c.name for c in rover.commands}
    assert names == {"move_forward", "stop"}, "a generic motor command would be the fallback DEV-014 forbids"
    assert all(c.authority is Authority.MOTION for c in rover.commands)


@pytest.mark.unit
def test_the_envelope_bounds_speed_distance_and_requires_supervision() -> None:
    envelope = MotionEnvelope(
        device_id="rover-1", max_speed_mps=0.3, max_distance_m=2.0, require_line_of_sight=True, supervised_by=""
    )
    ok, why = envelope.check(speed_mps=0.9, distance_m=1.0)
    assert ok is False and "exceeds the envelope" in why
    ok, why = envelope.check(speed_mps=0.1, distance_m=5.0)
    assert ok is False and "exceeds the envelope" in why
    ok, why = envelope.check(speed_mps=0.1, distance_m=1.0)
    assert ok is False and "line-of-sight" in why


@pytest.mark.unit
def test_the_vehicle_motion_request_is_refused_as_aspirational_not_as_missing_code() -> None:
    answer = refusal_for("transport.vehicle_retrieval_from_distance", vehicle_retrieval_workflow())
    assert answer["state"] == "unsupported"
    assert "autonomous" in " ".join(answer["blocking_dependencies"])
    assert "is not autonomous retrieval" in answer["notes"]
    assert answer["sources"], "a refusal of this weight cites its sources"


@pytest.mark.unit
def test_send_destination_is_a_control_command_that_never_claims_driving() -> None:
    from devices.motion import VEHICLE_SEND_DESTINATION

    assert VEHICLE_SEND_DESTINATION.authority is Authority.CONTROL
    assert "does not drive the vehicle" in VEHICLE_SEND_DESTINATION.description
    assert VEHICLE_SEND_DESTINATION.requires_observation_to_complete is True


# ── Stop, modelled differently on purpose ────────────────────────────────────


@pytest.mark.unit
def test_a_stop_is_offered_only_where_the_device_documents_one() -> None:
    dispatcher = Dispatcher()
    supported = dispatcher.send_stop(
        device_id="rover-1",
        owner="alice",
        context=_rover_context(motion=MotionSafetyRecord(device_id="rover-1")),
        confirmation="operator stop",
    )
    assert supported.refusal is None
    assert supported.state is ActionState.SENT
    assert supported.completion_verifiable is False
    assert "device-local" in supported.history[-1].reason

    unsupported = Dispatcher().send_stop(
        device_id="cam-1",
        owner="alice",
        context=DispatchContext(
            owner="alice",
            capabilities={},
            device_class=documented_camera(),
            gateway_ok=(True, "ok"),
            now=NOW,
        ),
        confirmation="operator stop",
    )
    assert unsupported.refusal is Refusal.UNSUPPORTED
    assert "does not document a stop operation" in unsupported.refusal_reasons[0]


@pytest.mark.unit
def test_a_stop_is_refused_when_the_gateway_identity_is_stale() -> None:
    dispatcher = Dispatcher()
    record = dispatcher.send_stop(
        device_id="rover-1",
        owner="alice",
        context=_rover_context(gateway_ok=(False, "gateway 'gw-home' rotated; binding no longer matches")),
        confirmation="operator stop",
    )
    assert record.refusal is Refusal.STALE_GATEWAY
    assert "rotated" in record.refusal_reasons[0]


# ── Automation ───────────────────────────────────────────────────────────────


def _automation(*, authority: Authority, operation: str, due_in_seconds: int = -60) -> Automation:
    return Automation(
        automation_id=f"auto-{operation}",
        owner="alice",
        device_id="kitchen:light",
        operation=operation,
        authority=authority,
        parameters={},
        schedule="daily at 07:00",
        next_due=NOW + timedelta(seconds=due_in_seconds),
    )


@pytest.mark.unit
def test_a_restart_blocks_motion_and_sensitive_schedules_and_lets_a_light_come_back() -> None:
    engine = AutomationEngine(Dispatcher())
    light = _automation(authority=Authority.CONTROL, operation="turn_on")
    lock = _automation(authority=Authority.SENSITIVE, operation="lock")
    move = _automation(authority=Authority.MOTION, operation="move_forward")
    for a in (light, lock, move):
        engine.add(a)

    blocked = engine.after_restart(now=NOW)
    blocked_ids = {b["automation_id"] for b in blocked}
    assert blocked_ids == {"auto-lock", "auto-move_forward"}
    assert light.state is AutomationState.ENABLED
    assert lock.state is AutomationState.BLOCKED_AFTER_RESTART
    assert move.state is AutomationState.BLOCKED_AFTER_RESTART
    assert all(a.next_due > NOW for a in (lock, move)), "a blocked schedule resumes in the future, not now"
    summary = blocked_after_restart_summary([light, lock, move])
    assert summary["count"] == 2
    assert "person decides" in summary["statement"]


@pytest.mark.unit
def test_a_blocked_schedule_records_that_it_did_not_catch_up() -> None:
    engine = AutomationEngine(Dispatcher())
    lock = _automation(authority=Authority.SENSITIVE, operation="lock")
    engine.add(lock)
    engine.after_restart(now=NOW)
    lock.next_due = NOW - timedelta(minutes=1)  # force it due, as a restart would find it

    logs = engine.run_due(
        contexts=lambda a: _light_context(capabilities={"lock": CapabilityState.READY}),
        now=NOW,
    )
    assert len(logs) == 1
    assert logs[0].outcome is RunOutcome.SKIPPED_NO_CATCHUP
    assert "replay after a restart" in logs[0].detail
    assert "person decides" not in logs[0].detail  # that sentence belongs to the summary, not the log


@pytest.mark.unit
def test_a_missed_window_beyond_the_bound_is_skipped_with_the_lateness_quoted() -> None:
    engine = AutomationEngine(Dispatcher())
    light = _automation(authority=Authority.CONTROL, operation="turn_on")
    light.next_due = NOW - timedelta(hours=3)
    engine.add(light)

    logs = engine.run_due(contexts=lambda a: _light_context(), now=NOW)
    assert logs[0].outcome is RunOutcome.SKIPPED_NO_CATCHUP
    assert logs[0].catch_up is True
    assert "beyond the" in logs[0].detail and "act late" in logs[0].detail


@pytest.mark.unit
def test_a_person_holding_the_device_defers_the_schedule() -> None:
    engine = AutomationEngine(Dispatcher())
    light = _automation(authority=Authority.CONTROL, operation="turn_on")
    engine.add(light)
    engine.operator_override("auto-turn_on", by="alice")

    logs = engine.run_due(contexts=lambda a: _light_context(), now=NOW)
    assert logs[0].outcome is RunOutcome.DEFERRED_MANUAL
    assert "holds this device" in logs[0].detail

    engine.release_override("auto-turn_on")
    assert light.state is AutomationState.ENABLED


@pytest.mark.unit
def test_a_refused_schedule_logs_the_refusal_rather_than_retrying() -> None:
    """Retrying a refused command would be a loop against a physical system."""
    engine = AutomationEngine(Dispatcher())
    light = _automation(authority=Authority.CONTROL, operation="turn_on")
    engine.add(light)

    logs = engine.run_due(
        contexts=lambda a: _light_context(capabilities={"turn_on": CapabilityState.UNPROVEN}), now=NOW
    )
    assert logs[0].outcome is RunOutcome.REFUSED
    assert logs[0].attempts == 1, "a refusal is decided once, not retried"
    assert "unproven" in logs[0].detail.lower() or "capability state" in logs[0].detail


@pytest.mark.unit
def test_a_sent_command_is_not_retried_by_the_scheduler() -> None:
    """The outcome is decided by an observation, not by sending it again."""
    engine = AutomationEngine(Dispatcher())
    light = _automation(authority=Authority.CONTROL, operation="turn_on")
    engine.add(light)

    logs = engine.run_due(contexts=lambda a: _light_context(), now=NOW)
    assert logs[0].attempts == 1
    assert "observation" in logs[0].detail
    assert len(engine.dispatcher.actions) == 1, "exactly one physical command was created"
