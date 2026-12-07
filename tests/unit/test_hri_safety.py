"""Human-robot interaction safety layer (domain 37): override precedence, envelope, confirmation, audit."""

from __future__ import annotations

import dataclasses

import pytest

from ai.hri import (
    ConfirmationGate,
    ConfirmationRefused,
    InteractionAuditLog,
    IntentMessage,
    MotionRequest,
    Principal,
    SafetyEnvelope,
    SharedControlArbiter,
    Zone,
)
from ai.twin import CommandProposal

DEV = "arm-1"


def intent(i: str, who: Principal, actor: str, cmd: str, t: float, dev: str = DEV) -> IntentMessage:
    return IntentMessage(i, who, actor, dev, cmd, {}, t, "" if who is Principal.HUMAN else "because")


def envelope() -> SafetyEnvelope:
    return SafetyEnvelope(
        max_speed=1.0,
        workspace=Zone("ws", (-1, -1, 0), (1, 1, 1)),
        zones=(
            Zone("bench", (0.5, 0.5, 0), (1, 1, 1), forbidden=True),
            Zone("slow", (-1, -1, 0), (-0.5, -0.5, 1), speed_limit=0.2),
        ),
    )


def ok_move(**kw) -> MotionRequest:
    base = {"speed": 0.2, "target": (0.0, 0.0, 0.5), "human_distance": 3.0}
    return MotionRequest(**{**base, **kw})


# --- arbitration ---------------------------------------------------------------------------


def test_human_beats_a_later_ai_intent():
    a = SharedControlArbiter()
    d = a.arbitrate(
        DEV, [intent("h", Principal.HUMAN, "ann", "move", 1.0), intent("a", Principal.AI, "agent", "move", 5.0)]
    )
    assert d.winner.id == "h" and d.executed is False
    assert {m.id: why for m, why in d.rejected} == {"a": "overridden_by_human"}


def test_override_latches_until_a_human_releases():
    a = SharedControlArbiter()
    a.arbitrate(DEV, [intent("h", Principal.HUMAN, "ann", "move", 1.0)])
    assert a.override_active(DEV)
    d = a.arbitrate(DEV, [intent("a", Principal.AI, "agent", "move", 9.0)])
    assert d.winner is None and d.reason == "human_override_latched"
    with pytest.raises(PermissionError):
        a.release_override(DEV, intent("a2", Principal.AI, "agent", "release", 10.0))
    assert a.override_active(DEV)
    a.release_override(DEV, intent("h2", Principal.HUMAN, "ann", "release", 11.0))
    assert a.arbitrate(DEV, [intent("a3", Principal.AI, "agent", "move", 12.0)]).winner.id == "a3"


def test_human_stop_beats_everything_and_ai_stop_does_not_latch():
    a = SharedControlArbiter()
    d = a.arbitrate(
        DEV, [intent("a", Principal.AI, "agent", "move", 9.0), intent("s", Principal.HUMAN, "ann", "e_stop", 1.0)]
    )
    assert d.winner.id == "s" and a.override_active(DEV)
    b = SharedControlArbiter()
    d = b.arbitrate(DEV, [intent("s", Principal.AI, "agent", "stop", 1.0)])
    assert d.winner.id == "s" and not b.override_active(DEV)


def test_latest_wins_among_non_humans_and_devices_are_separate():
    a = SharedControlArbiter()
    d = a.arbitrate(
        DEV,
        [
            intent("1", Principal.AI, "x", "move", 1.0),
            intent("2", Principal.AUTOMATION, "y", "move", 2.0),
            intent("o", Principal.HUMAN, "ann", "move", 3.0, dev="other"),
        ],
    )
    assert d.winner.id == "2"
    assert ("o", "other_device") in [(m.id, w) for m, w in d.rejected]
    assert not a.override_active(DEV)


def test_non_human_intent_needs_rationale():
    with pytest.raises(ValueError):
        IntentMessage("x", Principal.AI, "agent", DEV, "move", {}, 1.0)


# --- envelope ------------------------------------------------------------------------------


def test_envelope_accepts_safe_motion():
    assert envelope().check(ok_move()).ok


@pytest.mark.parametrize(
    "req,violation",
    [
        (ok_move(speed=2.0), "speed_over_max"),
        (ok_move(target=(5, 0, 0.5)), "target_outside_workspace"),
        (ok_move(target=(0.7, 0.7, 0.5)), "target_in_forbidden_zone"),
        (ok_move(target=(-0.8, -0.8, 0.5), speed=0.5), "speed_over_zone_limit"),
        (ok_move(human_distance=0.2), "human_too_close"),
        (ok_move(human_distance=1.0, speed=0.5), "speed_over_near_human_limit"),
        (ok_move(human_distance=None), "human_distance_unknown"),
        (ok_move(speed=None), "speed_missing_or_invalid"),
        (ok_move(speed=float("nan")), "speed_missing_or_invalid"),
        (MotionRequest(0.1, None, 3.0), "target_missing_or_invalid"),
    ],
)
def test_envelope_violations(req, violation):
    res = envelope().check(req)
    assert not res.ok and any(v.startswith(violation) for v in res.violations)


def test_envelope_rejects_nonsense_limits():
    with pytest.raises(ValueError):
        SafetyEnvelope(max_speed=0.1, workspace=Zone("w", (0, 0, 0), (1, 1, 1)), near_human_speed=0.5)


# --- proposals -----------------------------------------------------------------------------


def proposal(t: float = 100.0) -> CommandProposal:
    return CommandProposal(DEV, "move", {"x": 0}, "tidy bench", t)


def test_confirmation_requires_a_different_human_and_is_single_use():
    g = ConfirmationGate(envelope())
    key = g.submit(proposal(), "agent", ok_move())
    with pytest.raises(ConfirmationRefused, match="only a human"):
        g.confirm(key, intent("a", Principal.AI, "agent2", "confirm", 101.0), 101.0, ok_move())
    with pytest.raises(ConfirmationRefused, match="proposer"):
        g.confirm(key, intent("h0", Principal.HUMAN, "agent", "confirm", 101.0), 101.0, ok_move())
    done = g.confirm(key, intent("h", Principal.HUMAN, "ann", "confirm", 102.0), 102.0, ok_move())
    assert done.confirmed_by == "ann" and done.executed is False and done.proposal.executed is False
    with pytest.raises(ConfirmationRefused, match="unknown or already-used"):
        g.confirm(key, intent("h", Principal.HUMAN, "ann", "confirm", 103.0), 103.0, ok_move())
    with pytest.raises(ValueError):
        dataclasses.replace(done, executed=True)


def test_proposal_expires():
    g = ConfirmationGate(envelope(), ttl_s=10)
    key = g.submit(proposal(), "agent", ok_move())
    with pytest.raises(ConfirmationRefused, match="expired"):
        g.confirm(key, intent("h", Principal.HUMAN, "ann", "confirm", 200.0), 200.0, ok_move())


def test_envelope_enforced_at_submit_and_again_at_confirm():
    g = ConfirmationGate(envelope())
    with pytest.raises(ConfirmationRefused, match="speed_over_max"):
        g.submit(proposal(), "agent", ok_move(speed=3.0))
    key = g.submit(proposal(), "agent", ok_move())
    with pytest.raises(ConfirmationRefused, match="human_too_close"):
        g.confirm(key, intent("h", Principal.HUMAN, "ann", "confirm", 101.0), 101.0, ok_move(human_distance=0.1))


# --- audit ---------------------------------------------------------------------------------


def test_audit_chain_detects_tampering():
    g = ConfirmationGate(envelope())
    key = g.submit(proposal(), "agent", ok_move())
    g.confirm(key, intent("h", Principal.HUMAN, "ann", "confirm", 101.0), 101.0, ok_move())
    log = g.audit
    assert [e.kind for e in log.entries()] == ["proposal_submitted", "proposal_confirmed"] and log.verify()
    log._entries[0] = dataclasses.replace(log._entries[0], actor="mallory")
    assert not log.verify()


def test_arbiter_audits_every_decision():
    a = SharedControlArbiter(InteractionAuditLog())
    a.arbitrate(DEV, [intent("h", Principal.HUMAN, "ann", "move", 1.0)])
    assert a.audit.entries()[0].kind == "arbitrated" and a.audit.verify()
