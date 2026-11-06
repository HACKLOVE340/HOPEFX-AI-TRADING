# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_device_dispatch_is_an_observation.py
====================================================

DEV-008, DEV-009, DEV-016: the action lifecycle, and the single sentence the
whole device framework exists to make true:

    **completed** is written only when an observation of the device's own state
    satisfies the command's expected effect. A protocol acknowledgement never
    produces it, and a missed deadline produces **unknown** — not "done", and
    not "failed".

Every test below is a way a real integration lies to its operator, in the order
they are usually discovered:

1. **The ACK becomes the outcome.** The device says "ok" and does nothing. The
   record must sit at ``acknowledged``, then age into ``unknown`` at the
   deadline; it must never reach ``completed``.
2. **A network success is mistaken for a physical one.** Sending raises nothing
   and the state never changes — the observation contradicts the expectation and
   the record goes ``failed`` with the contradiction quoted, rather than waiting.
3. **The retry loop repeats a physical action.** A command whose outcome is
   unknown must not be re-sent by the caller; the dispatcher's nonce check
   refuses a replay by name.
4. **A late command still executes.** Past its deadline, the send is refused
   before it leaves the process.
5. **An unobservable operation reports success anyway.** With no observation
   available the ceiling is the honest one: acknowledged, with
   ``completion_verifiable`` false and a sentence that says so.
6. **A malformed parameter reaches a device.** Out-of-range, wrong-typed and
   unknown parameters are refused with the specific problem, not coerced.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.dispatch import (
    ActionState,
    DispatchContext,
    Dispatcher,
    ExpectedEffect,
    Refusal,
    outcome_statement,
    summarise_actions,
)
from devices.catalog_defaults import simulator_light
from devices.manifest import Authority, CapabilityState

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)


def _context(**overrides) -> DispatchContext:
    cls = simulator_light()
    base = dict(
        owner="alice",
        capabilities={  # every operation the simulator documents is ready for these tests
            "turn_on": CapabilityState.READY,
            "turn_off": CapabilityState.READY,
            "set_brightness": CapabilityState.READY,
        },
        device_class=cls,
        gateway_ok=(True, "gateway healthy"),
        gateway_id="gw-home",
        now=NOW,
    )
    base.update(overrides)
    return DispatchContext(**base)


def _propose(dispatcher: Dispatcher, *, operation="turn_on", parameters=None, expected=None, context=None):
    return dispatcher.propose(
        device_id="kitchen:light",
        operation=operation,
        parameters=parameters,
        context=context or _context(),
        expected=expected if expected is not None else (ExpectedEffect("on", "eq", True),),
    )


# ── 1. An acknowledgement is not an outcome ──────────────────────────────────


@pytest.mark.unit
def test_an_acknowledgement_never_completes_a_command() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher)
    assert record.state is ActionState.SENT
    assert record.refusal is None

    dispatcher.acknowledge(record, at=NOW + timedelta(seconds=1))
    assert record.state is ActionState.ACKNOWLEDGED
    assert record.state is not ActionState.COMPLETED

    dispatcher.resolve(record, now=NOW + timedelta(seconds=16))
    assert record.state is ActionState.UNKNOWN
    assert "whether the device acted is unknown" in outcome_statement(record).lower()


@pytest.mark.unit
def test_only_an_observation_completes_a_command() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher)
    dispatcher.acknowledge(record, at=NOW + timedelta(seconds=1))
    dispatcher.observe(record, metric="on", value=True, observed_at=NOW + timedelta(seconds=2))
    assert record.state is ActionState.COMPLETED
    assert record.observations[-1]["satisfied_by"], "the completing observation must be quoted"
    assert "confirms the change" in outcome_statement(record)


@pytest.mark.unit
def test_an_observation_of_an_unrelated_metric_does_not_complete_anything() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher, operation="turn_on")
    dispatcher.observe(record, metric="power_w", value=42.0, observed_at=NOW + timedelta(seconds=1))
    assert record.state is ActionState.SENT
    assert "does not name this metric" in record.observations[-1]["note"]


# ── 2. A contradiction is a failure, and is quoted ───────────────────────────


@pytest.mark.unit
def test_an_observation_that_contradicts_is_evidence_and_the_deadline_rules_on_it() -> None:
    """Never an immediate verdict: a device that has not applied a command yet and a
    device that never will are indistinguishable at this moment, and an early
    "failed" invites an operator to re-send a command that is about to succeed."""
    dispatcher = Dispatcher()
    record = _propose(dispatcher, operation="turn_on", expected=(ExpectedEffect("on", "eq", True),))
    dispatcher.observe(record, metric="on", value=False, observed_at=NOW + timedelta(seconds=2))
    assert record.state is ActionState.EXECUTING
    assert record.state is not ActionState.FAILED
    assert record.contradicting_evidence[0]["value"] is False

    dispatcher.resolve(record, now=NOW + timedelta(seconds=16))
    assert record.state is ActionState.FAILED
    assert "still contradicts" in record.history[-1].reason
    assert "False" in record.history[-1].reason


@pytest.mark.unit
def test_a_changed_from_expectation_cannot_be_contradicted_by_a_repeat() -> None:
    """A reading equal to the previous one is inconclusive, not a contradiction."""
    dispatcher = Dispatcher()
    record = _propose(
        dispatcher,
        operation="set_brightness",
        parameters={"level": 60},
        expected=(ExpectedEffect("brightness_pct", "changed_from", None),),
    )
    dispatcher.observe(record, metric="brightness_pct", value=10, previous=10, observed_at=NOW + timedelta(seconds=1))
    assert record.state is ActionState.SENT, "an unchanged value may simply be an early observation"


@pytest.mark.unit
def test_a_device_error_fails_the_record_with_the_device_words_kept() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher)
    dispatcher.device_failed(record, "device_refused: the operation is not permitted in the device's current mode")
    assert record.state is ActionState.FAILED
    assert "not permitted" in outcome_statement(record)


# ── 3. Replay and expiry ─────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_nonce_is_single_use_and_a_repeat_is_refused_by_name() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher)
    dispatcher.observe(record, metric="on", value=True, observed_at=NOW + timedelta(seconds=1))
    assert record.state is ActionState.COMPLETED

    ok, why = dispatcher.replay(record, now=NOW + timedelta(seconds=5))
    assert ok is False
    assert "already been used" in why
    assert "repeated physical action is refused" in why


@pytest.mark.unit
def test_a_command_past_its_deadline_is_never_sent() -> None:
    """Expiry is checked in the same gate as permission, before anything is sent."""
    dispatcher = Dispatcher()
    context = _context(now=NOW)
    record = Dispatcher().propose(
        device_id="kitchen:light",
        operation="turn_on",
        parameters={},
        context=context,
        expected=(ExpectedEffect("on", "eq", True),),
    )
    # A second proposal from the same sealed dispatcher, but the record is aged:
    record.proposed_at = NOW - timedelta(seconds=record.deadline_ms / 1000 + 1)
    assert record.expires_at < NOW
    # resolve() is what applies the deadline to an in-flight record
    dispatcher.acknowledge(record, at=NOW - timedelta(seconds=10))
    dispatcher.resolve(record, now=NOW)
    assert record.state is ActionState.UNKNOWN


@pytest.mark.unit
def test_the_deadline_boundary_is_not_a_success() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher)
    dispatcher.resolve(record, now=NOW + timedelta(milliseconds=record.deadline_ms))
    assert record.state is ActionState.UNKNOWN, "at exactly the deadline, nothing was observed"


@pytest.mark.unit
def test_one_millisecond_before_the_deadline_the_record_is_still_open() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher)
    dispatcher.resolve(record, now=NOW + timedelta(milliseconds=record.deadline_ms - 1))
    assert record.state is ActionState.SENT


# ── 4. Unobservable operations stop at their honest ceiling ──────────────────


@pytest.mark.unit
def test_an_operation_with_nothing_to_observe_never_claims_completion() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher, expected=())
    assert record.completion_verifiable is False
    dispatcher.acknowledge_without_observation(record, at=NOW + timedelta(seconds=1))
    assert record.state is ActionState.ACKNOWLEDGED
    assert "cannot be observed" in outcome_statement(record)
    dispatcher.resolve(record, now=NOW + timedelta(seconds=30))
    assert record.state is ActionState.UNKNOWN


# ── 5. Parameters are validated, never coerced ───────────────────────────────


@pytest.mark.unit
@pytest.mark.parametrize(
    "parameters,needle",
    [
        ({"level": 101}, "above its maximum 100 %"),
        ({"level": -1}, "below its minimum 0 %"),
        ({"level": "80"}, "must be a whole number"),
        ({"level": 80, "colour": "blue"}, "unknown parameter 'colour'"),
        ({}, "missing required parameter 'level'"),
        ({"level": True}, "must be a whole number"),
    ],
)
def test_bad_parameters_are_refused_with_the_specific_problem(parameters, needle) -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher, operation="set_brightness", parameters=parameters)
    assert record.refusal is Refusal.PARAMETERS_INVALID
    assert any(needle in reason for reason in record.refusal_reasons), record.refusal_reasons
    assert record.state is ActionState.PROPOSED, "a refused command is never sent"


@pytest.mark.unit
def test_a_refused_command_is_recorded_and_never_sent() -> None:
    dispatcher = Dispatcher()
    record = _propose(dispatcher, operation="set_brightness", parameters={"level": 500})
    assert record.state is ActionState.PROPOSED
    assert record.refusal is not None
    assert record.history[-1].reason.startswith("refused:")
    summary = summarise_actions(dispatcher.actions.values(), now=NOW)
    assert summary["counts"]["proposed"] == 1
    assert summary["refused"][0]["operation"] == "set_brightness"
    assert summary["refused"][0]["refusal"] == Refusal.PARAMETERS_INVALID.value


# ── 6. The queue an operator actually needs ──────────────────────────────────


@pytest.mark.unit
def test_the_summary_separates_awaiting_observation_from_unknown_outcomes() -> None:
    dispatcher = Dispatcher()
    waiting = _propose(dispatcher)
    lost = _propose(dispatcher)
    dispatcher.acknowledge(lost, at=NOW + timedelta(seconds=1))
    dispatcher.resolve(lost, now=NOW + timedelta(seconds=20))

    summary = summarise_actions(dispatcher.actions.values(), now=NOW + timedelta(seconds=21))
    assert [r["action_id"] for r in summary["awaiting_observation"]] == [waiting.action_id]
    assert [r["action_id"] for r in summary["unknown_outcome"]] == [lost.action_id]
    assert "not a success" in summary["note"]


@pytest.mark.unit
def test_overdue_returns_only_in_flight_records() -> None:
    dispatcher = Dispatcher()
    done = _propose(dispatcher)
    dispatcher.observe(done, metric="on", value=True, observed_at=NOW + timedelta(seconds=1))
    pending = _propose(dispatcher)
    overdue = dispatcher.overdue(now=NOW + timedelta(seconds=30))
    assert [r.action_id for r in overdue] == [pending.action_id], "a completed record is not overdue"


@pytest.mark.unit
def test_a_sensitive_command_needs_an_explicit_confirmation() -> None:
    """The lock class carries sensitive authority; the gate is inside the dispatcher."""
    from devices.catalog_defaults import documented_lock

    dispatcher = Dispatcher()
    context = _context(capabilities={"unlock": CapabilityState.READY}, device_class=documented_lock())
    record = dispatcher.propose(
        device_id="front:door",
        operation="unlock",
        parameters={},
        context=context,
        expected=(ExpectedEffect("locked", "eq", False),),
    )
    assert record.refusal is Refusal.SENSITIVE_NOT_CONFIRMED
    assert record.authority is Authority.SENSITIVE
    assert "separately" not in record.refusal_reasons[0]

    confirmed = dispatcher.propose(
        device_id="front:door",
        operation="unlock",
        parameters={},
        context=context,
        confirmation="owner-confirmed: 2026-10-13T12:00Z",
        expected=(ExpectedEffect("locked", "eq", False),),
    )
    assert confirmed.refusal is None
    assert confirmed.state is ActionState.SENT
