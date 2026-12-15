# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_step_up_authorization_is_bound_per_action.py
============================================================
Stepped-up authorization: face plus the account's own second factor, per action.

The owner's direction (2026-10-13) was that the highest-risk superadmin actions
are authorized by face recognition "with other available security" rather than
refused. The design commitments that came with it are what this file pins:

* **A challenge is bound to the session and to the exact operation.** A session is
  stealable and a request is replayable, so a proof minted for one session, one
  operator, one action or one set of parameters must not spend anywhere else.
* **Both factors, always.** Face and the account's own TOTP; a proof is issued
  only when every required factor passed, and a refusal names *every* check that
  failed.
* **Liveness is structural and says so.** Enough frames, and frames that differ.
  It is named for what it is and does not claim presentation-attack detection.
* **Fail closed, by name.** No matcher configured is
  ``biometric_matcher_not_configured``, not a pass; an unrecognised policy value
  is ``enforce``, not a quiet downgrade; an attempt that cannot be recorded is a
  refusal, not a silent success.
* **Every factor attempt is appended, pass or fail**, with the matcher that
  produced it — a refusal is the case somebody asks about afterwards.
* **A proof is single-use**, spent by compare-and-set, and the executing route
  records which mechanism authorized the action.
* **Emulated evidence is labelled and measured.** The emulated matcher's
  false-accept behaviour is measured and reported as emulated, never quoted as a
  production measurement.

Each of these is also one injected defect in
``audit-2026-10/inject_step_up_defects.py``; the controls below are what those
defects are measured against.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from api.superadmin import step_up as su_api
from api.superadmin import trading_interventions as iv
from core.ai_tool_permissions import authorization_binding_hash, parameters_hash
from core.step_up import (
    EmulatedFaceMatcher,
    NullFaceMatcher,
    StepUpRefusal,
    StepUpService,
    evaluate_liveness,
    measure_false_accept_rate,
    step_up_mode,
)
from persistence.step_up_store import StepUpStore, StepUpStorageUnavailable

pytestmark = pytest.mark.unit

ACTION = "trading.operator_intervention.close_position"


# ── Fakes ────────────────────────────────────────────────────────────────────


class _Position:
    def __init__(self, position_id: str, symbol: str = "EURUSD") -> None:
        self.id = position_id
        self.symbol = symbol
        self.side = "long"
        self.quantity = 1.0
        self.entry_price = 1.1
        self.current_price = 1.1
        self.unrealized_pnl = 0.0
        self.opened_at = None


class _Broker:
    def __init__(self, positions: list[_Position]) -> None:
        self._positions = list(positions)
        self.close_calls: list[str] = []

    async def get_positions(self):
        return list(self._positions)

    async def close_position(self, position_id: str):
        self.close_calls.append(position_id)
        self._positions = [p for p in self._positions if p.id != position_id]
        # The close route reads the answer through interpret_broker_ack: only an
        # explicit confirmation is one (a bare P&L dict is an unknown answer).
        return {"success": True, "realized_pnl": 12.5}


class _Resolution:
    def __init__(self, broker) -> None:
        self.broker = broker
        self.isolated = True
        self.reason = ""


class _Registry:
    def __init__(self, resolution: _Resolution) -> None:
        self._resolution = resolution

    async def resolve(self, user_id: str):
        return self._resolution


def _user(sub: str = "operator-a", jti: str = "session-1a2b") -> TokenPayload:
    return TokenPayload(sub=sub, role="superadmin", two_factor_verified=True, jti=jti)


def _frames(seed: float = 0.0, count: int = 3) -> list[list[float]]:
    """Frames that differ from one another, as a live capture's would."""
    return [[seed + i, 1.0 + i * 0.1, 2.0 - i * 0.05] for i in range(count)]


def _reference() -> list[float]:
    return [0.0, 1.0, 2.0]


def _service(tmp_path, **kwargs) -> StepUpService:
    store = StepUpStore(tmp_path / "step-up.sqlite3")
    store.enrol_reference("operator-a", _reference(), kind="emulated")
    kwargs.setdefault("matcher", EmulatedFaceMatcher())
    kwargs.setdefault("second_factor", lambda user_ref, code: (code == "135791", "checked"))
    return StepUpService(store, **kwargs)


def _challenge(service: StepUpService, *, session_ref="session-1a2b", action=ACTION, parameters=None, scope="user-1"):
    return service.issue_challenge(
        user_ref="operator-a",
        session_ref=session_ref,
        action=action,
        parameters=parameters if parameters is not None else {"position_id": "pos-1"},
        scope=scope,
    )


def _mint(service: StepUpService, **kwargs) -> dict:
    challenge = _challenge(service, **kwargs)
    return service.verify(
        challenge["challenge_id"],
        user_ref="operator-a",
        session_ref=kwargs.get("session_ref", "session-1a2b"),
        nonce=challenge["nonce"],
        frames=_frames(),
        totp_code="135791",
    )


# ── The HTTP harness ─────────────────────────────────────────────────────────


def _client(monkeypatch, tmp_path, *, broker=None, sub="operator-a", jti="session-1a2b", mode="either"):
    monkeypatch.setenv("HOPEFX_INTERVENTION_LEDGER", str(tmp_path / "interventions.sqlite3"))
    monkeypatch.setenv("HOPEFX_APPROVAL_STORE_PATH", str(tmp_path / "approvals.sqlite3"))
    monkeypatch.setenv("HOPEFX_STEP_UP_LEDGER", str(tmp_path / "step-up.sqlite3"))
    monkeypatch.setenv("HOPEFX_OPERATOR_INTERVENTIONS", "paper")
    monkeypatch.setenv("HOPEFX_STEP_UP", mode)
    monkeypatch.delenv("HOPEFX_STEP_UP_EMULATED", raising=False)
    iv.reset_stores()
    su_api.reset_step_up()

    if broker is not None:
        monkeypatch.setattr("core.account_registry.get_account_registry", lambda: _Registry(_Resolution(broker)))

    # The execute route runs `risk.enforcement.enforce_pre_trade_gates()` (since
    # 97108ffcf), which refuses 503 "risk manager not initialised" when
    # `app_state.risk_manager` is None, as it is in a bare test app. Install a real
    # RiskManager for this test and let monkeypatch put the attribute back; the
    # route is not made to tolerate a missing one.
    from core.app_state import app_state
    from risk.manager import RiskManager

    monkeypatch.setattr(app_state, "risk_manager", RiskManager())

    app = FastAPI()
    app.include_router(iv.router, prefix="/api/superadmin")
    app.include_router(su_api.router, prefix="/api/superadmin")
    holder = {"sub": sub, "jti": jti}
    app.dependency_overrides[get_current_user] = lambda: _user(holder["sub"], holder["jti"])
    client = TestClient(app)
    client.acting_as = holder  # type: ignore[attr-defined]
    return client


def _install_emulated_matcher(client, tmp_path, *, threshold: float = 0.80) -> StepUpService:
    """Point the route's service at an emulated matcher and a deterministic factor."""
    store = StepUpStore(tmp_path / "step-up.sqlite3")
    store.enrol_reference(client.acting_as["sub"], _reference(), kind="emulated")
    service = StepUpService(
        store,
        matcher=EmulatedFaceMatcher(threshold),
        second_factor=lambda user_ref, code: (code == "135791", "the TOTP code verified"),
    )
    su_api._SERVICE = service
    return service


def _request_intervention(client, *, account="user-1", position="pos-1"):
    return client.post(
        "/api/superadmin/trading/interventions",
        json={
            "account_user_id": account,
            "position_id": position,
            "reason": "book exposure must be closed before the audit",
            "confirmation": account,
        },
    )


def _approve(client, intervention_id, *, sub="operator-b"):
    client.acting_as["sub"] = sub  # type: ignore[attr-defined]
    return client.post(f"/api/superadmin/trading/interventions/{intervention_id}/approve", json={"note": ""})


# ── Control 1: the binding — session, operator, action, parameters ───────────


def test_a_challenge_is_bound_to_the_session_that_asked_for_it(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service, session_ref="session-1a2b")

    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-other",  # the same operator, a different session
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("session_mismatch" in check for check in refused.value.failed_checks), refused.value.failed_checks


def test_a_token_without_a_session_cannot_be_bound_and_is_refused(tmp_path):
    service = _service(tmp_path)
    with pytest.raises(StepUpRefusal) as refused:
        _challenge(service, session_ref="")
    assert any("session_not_identifiable" in check for check in refused.value.failed_checks)


def test_a_challenge_is_bound_to_the_operator_it_was_issued_to(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-b",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("challenge_not_yours" in check for check in refused.value.failed_checks)


def test_the_nonce_must_be_the_one_this_challenge_issued(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce="a-different-nonce",
            frames=_frames(),
            totp_code="135791",
        )
    assert any("nonce_mismatch" in check for check in refused.value.failed_checks)


def test_a_proof_spends_only_against_the_operation_it_was_bound_to(tmp_path):
    service = _service(tmp_path)
    proof = _mint(service)["proof"]
    proof_id = proof["proof_id"]

    assert (
        service.consume_proof(
            proof_id,
            user_ref="operator-a",
            session_ref="session-1a2b",
            action=ACTION,
            parameters={"position_id": "pos-2"},  # a different position
            scope="user-1",
        )
        is False
    ), "a proof bound to one position must not authorize another"
    assert (
        service.consume_proof(
            proof_id,
            user_ref="operator-a",
            session_ref="session-1a2b",
            action="trading.operator_intervention.something_else",
            parameters={"position_id": "pos-1"},
            scope="user-1",
        )
        is False
    ), "a proof bound to one action must not authorize another"
    assert (
        service.consume_proof(
            proof_id,
            user_ref="operator-a",
            session_ref="session-1a2b",
            action=ACTION,
            parameters={"position_id": "pos-1"},
            scope="user-2",  # a different account's book
        )
        is False
    ), "a proof bound to one scope must not authorize another"
    # and the binding it *was* minted for still spends...
    assert service.consume_proof(
        proof_id,
        user_ref="operator-a",
        session_ref="session-1a2b",
        action=ACTION,
        parameters={"position_id": "pos-1"},
        scope="user-1",
    )


def test_a_proof_is_single_use(tmp_path):
    service = _service(tmp_path)
    proof_id = _mint(service)["proof"]["proof_id"]
    spent = service.consume_proof(
        proof_id,
        user_ref="operator-a",
        session_ref="session-1a2b",
        action=ACTION,
        parameters={"position_id": "pos-1"},
        scope="user-1",
    )
    assert spent is True
    replayed = service.consume_proof(
        proof_id,
        user_ref="operator-a",
        session_ref="session-1a2b",
        action=ACTION,
        parameters={"position_id": "pos-1"},
        scope="user-1",
    )
    assert replayed is False, "a spent proof must not authorize a second execution"


def test_a_proof_minted_against_another_session_is_refused(tmp_path):
    service = _service(tmp_path)
    proof_id = _mint(service)["proof"]["proof_id"]
    assert (
        service.consume_proof(
            proof_id,
            user_ref="operator-a",
            session_ref="session-stolen",
            action=ACTION,
            parameters={"position_id": "pos-1"},
            scope="user-1",
        )
        is False
    ), "a proof is bound to the session that asked for it, not to the account alone"


def test_an_expired_challenge_cannot_be_answered(tmp_path):
    clock = {"now": 1_000.0}
    service = _service(tmp_path, clock=lambda: clock["now"], challenge_ttl=120.0)
    challenge = _challenge(service)
    clock["now"] += 121.0
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("challenge_expired" in check for check in refused.value.failed_checks)


def test_an_expired_proof_cannot_be_spent(tmp_path):
    clock = {"now": 1_000.0}
    service = _service(tmp_path, clock=lambda: clock["now"], proof_ttl=60.0)
    # the challenge TTL is the service default; only the proof is short here
    service.challenge_ttl = 10_000.0
    proof_id = _mint(service)["proof"]["proof_id"]
    clock["now"] += 61.0
    assert (
        service.consume_proof(
            proof_id,
            user_ref="operator-a",
            session_ref="session-1a2b",
            action=ACTION,
            parameters={"position_id": "pos-1"},
            scope="user-1",
        )
        is False
    ), "a proof past its expiry must not authorize anything"


def test_a_challenge_cannot_be_answered_twice(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    first = service.verify(
        challenge["challenge_id"],
        user_ref="operator-a",
        session_ref="session-1a2b",
        nonce=challenge["nonce"],
        frames=_frames(),
        totp_code="135791",
    )
    assert first["verified"] is True
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("challenge_already_used" in check for check in refused.value.failed_checks)


# ── Control 2: both factors, and liveness that is what it says ───────────────


def test_a_single_frame_is_not_liveness(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(count=1),
            totp_code="135791",
        )
    assert any("liveness_not_demonstrated" in check for check in refused.value.failed_checks)


def test_a_still_frame_repeated_is_not_liveness(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    still = [_frames()[0]] * 3
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=still,
            totp_code="135791",
        )
    assert any("frames_are_identical" in check for check in refused.value.failed_checks)


def test_liveness_says_exactly_what_it_checked(tmp_path):
    ok = evaluate_liveness(_frames())
    assert ok.ok is True
    assert ok.detail["frames_seen"] == 3
    assert ok.detail["frames_distinct"] is True
    too_few = evaluate_liveness(_frames(count=2))
    assert too_few.ok is False
    assert too_few.detail["min_frames"] == 3
    repeated = evaluate_liveness([_frames()[0]] * 5)
    assert repeated.ok is False
    assert repeated.detail["frames_distinct"] is False


def test_the_second_factor_is_required_not_optional(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code=None,
        )
    assert any("second_factor" in check for check in refused.value.failed_checks)


def test_a_wrong_second_factor_refuses_even_when_the_face_matched(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="000000",
        )
    assert any("second_factor" in check for check in refused.value.failed_checks)
    assert service.store.counts()["proofs"] == 0, "a failed factor must mint no proof"


def test_a_refusal_names_every_check_that_failed(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    service_store_reference = service.store.reference("operator-a")
    assert service_store_reference is not None
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(count=1),  # liveness fails
            totp_code=None,  # and the second factor is missing
        )
    checks = " | ".join(refused.value.failed_checks)
    assert "liveness_not_demonstrated" in checks, checks
    assert "second_factor" in checks, checks


def test_a_verifier_that_does_not_name_its_check_still_produces_a_named_refusal(tmp_path):
    """The seam is pluggable, so the service must name the factor itself.

    A second-factor verifier (or matcher) that returns "checked" on failure would
    otherwise produce a refusal reading "checked" — which tells an operator
    nothing about what to fix. The failure entry names the factor whatever the
    verifier's wording.
    """
    service = _service(tmp_path, second_factor=lambda user_ref, code: (False, "checked"))
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert refused.value.failed_checks == ["second_factor: checked"], refused.value.failed_checks
    attempt = next(a for a in service.store.attempts(challenge["challenge_id"]) if a["factor"] == "second_factor")
    assert attempt["reason"] == "checked", "the ledger keeps the verifier's own words"


def test_a_face_that_does_not_match_refuses(tmp_path):
    service = _service(tmp_path, matcher=EmulatedFaceMatcher(threshold=0.999999))
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=[[9.0, -4.0, 0.5]] * 3,  # a different person's capture, still "live"
            totp_code="135791",
        )
    assert any("face_did_not_match" in check for check in refused.value.failed_checks)


# ── Control 3: fail closed, by name ──────────────────────────────────────────


def test_no_matcher_configured_is_a_named_refusal_not_a_pass(tmp_path):
    """The default deployment has no matcher. That must refuse, loudly."""
    service = _service(tmp_path, matcher=NullFaceMatcher())
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("biometric_matcher_not_configured" in check for check in refused.value.failed_checks)
    assert service.store.counts()["proofs"] == 0


def test_no_enrolled_reference_is_a_named_refusal(tmp_path):
    store = StepUpStore(tmp_path / "empty.sqlite3")
    service = StepUpService(
        store,
        matcher=EmulatedFaceMatcher(),
        second_factor=lambda user_ref, code: (True, "checked"),
    )
    challenge = service.issue_challenge(
        user_ref="operator-a",
        session_ref="session-1a2b",
        action=ACTION,
        parameters={"position_id": "pos-1"},
        scope="user-1",
    )
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("no_enrolled_reference" in check for check in refused.value.failed_checks)


def test_an_unrecognised_policy_fails_closed_to_enforce(monkeypatch):
    for value in ("", "yes", "sure", "ENFORCE-ish", "either ", "strengthened"):
        monkeypatch.setenv("HOPEFX_STEP_UP", value)
        resolved = step_up_mode()
        assert resolved in ("either", "enforce"), resolved
    monkeypatch.setenv("HOPEFX_STEP_UP", "nonsense")
    assert step_up_mode() == "enforce", "an unreadable policy must not be downgraded to a weaker one"
    monkeypatch.setenv("HOPEFX_STEP_UP", "off")
    assert step_up_mode() == "off", "an explicit off is honoured"
    monkeypatch.setenv("HOPEFX_STEP_UP", "either")
    assert step_up_mode() == "either"


def test_the_ledger_refuses_to_be_process_local(tmp_path):
    with pytest.raises(ValueError, match="durable"):
        StepUpStore(":memory:")


def test_an_attempt_that_cannot_be_recorded_refuses_rather_than_passes(tmp_path, monkeypatch):
    service = _service(tmp_path)
    challenge = _challenge(service)

    def _unwritable(**_kwargs):
        raise StepUpStorageUnavailable("the disk is gone")

    monkeypatch.setattr(service.store, "record_attempt", _unwritable)
    with pytest.raises(StepUpRefusal) as refused:
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="135791",
        )
    assert any("attempt_not_recorded" in check for check in refused.value.failed_checks), refused.value.failed_checks


# ── Control 4: a record of every attempt, and an attributed proof ────────────


def test_a_refusal_leaves_a_record_of_the_factor_that_failed(tmp_path):
    service = _service(tmp_path)
    challenge = _challenge(service)
    with pytest.raises(StepUpRefusal):
        service.verify(
            challenge["challenge_id"],
            user_ref="operator-a",
            session_ref="session-1a2b",
            nonce=challenge["nonce"],
            frames=_frames(),
            totp_code="000000",
        )
    attempts = service.store.attempts(challenge["challenge_id"])
    assert attempts, "a refusal must leave a record — that is the case somebody asks about"
    factors = {(a["factor"], a["outcome"]) for a in attempts}
    assert ("second_factor", "fail") in factors, factors
    assert ("face", "pass") in factors, factors
    failed = [a for a in attempts if a["outcome"] == "fail"]
    assert failed and failed[0]["reason"], "a failed attempt must say why"
    assert service.store.counts()["proofs"] == 0


def test_a_pass_records_the_matcher_that_produced_it(tmp_path):
    service = _service(tmp_path)
    result = _mint(service)
    assert result["verified"] is True
    proof = result["proof"]
    assert proof["matcher_kind"] == "emulated", "an emulated verification must be labelled as such"
    assert proof["matcher"].startswith("emulated-cosine@")
    assert set(proof["factors"]) == {"face", "second_factor"}
    attempts = result["attempts"]
    face = next(a for a in attempts if a["factor"] == "face")
    assert face["outcome"] == "pass"
    assert face["score"] is not None, "a match must carry the score it was decided on"
    detail = json.loads(face["detail"]) if isinstance(face["detail"], str) else face["detail"]
    assert detail["matcher_kind"] == "emulated"


def test_the_emulated_matcher_is_measured_not_assumed(tmp_path):
    """The number behind the word 'emulated', and its label."""
    matcher = EmulatedFaceMatcher(threshold=0.80)
    import random

    rng = random.Random(4242)
    genuine = [rng.gauss(0, 1) for _ in range(64)]
    impostors = [[rng.gauss(0, 1) for _ in range(64)] for _ in range(200)]
    measured = measure_false_accept_rate(matcher, genuine, impostors)
    assert measured["attempts"] == 200
    assert measured["false_accept_rate"] is not None
    assert measured["false_accept_rate"] <= 0.10, measured
    assert measured["evidence_kind"] == "emulated-device"
    assert "not a production" in measured["basis"], measured["basis"]
    # and the control that makes the number mean something: a genuine probe passes
    similar = [v + rng.gauss(0, 0.05) for v in genuine]
    assert matcher.match(genuine, similar).accepted is True


# ── Control 5: the routes ────────────────────────────────────────────────────


def test_the_status_route_says_what_would_refuse_before_the_operator_tries(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    response = client.get("/api/superadmin/step-up/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "either"
    assert body["enrolled"] is False
    assert body["matcher"]["kind"] == "unconfigured"
    assert "biometric_matcher_not_configured" in body["would_refuse_with"], body
    assert body["factors_required"] == ["face", "second_factor"]


def test_the_status_route_says_an_enrolled_operator_is_ready(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _install_emulated_matcher(client, tmp_path)
    body = client.get("/api/superadmin/step-up/status").json()
    assert body["enrolled"] is True
    assert body["enrolled_kind"] == "emulated"
    assert body["matcher"]["kind"] == "emulated"
    assert body["would_refuse_with"] is None


def test_the_enrol_route_refuses_when_there_is_no_matcher_to_enrol_against(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    response = client.post("/api/superadmin/step-up/enrol", json={"reference": _reference()})
    assert response.status_code == 503, response.text
    assert "biometric_matcher_not_configured" in response.json()["detail"]
    assert su_api.step_up_store().counts()["references"] == 0, "nothing may be stored when it refuses"


def test_the_enrol_route_labels_an_emulated_enrolment(tmp_path, monkeypatch):
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setenv("HOPEFX_STEP_UP_EMULATED", "1")
    su_api.reset_step_up()
    response = client.post("/api/superadmin/step-up/enrol", json={"reference": _reference()})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "emulated"
    assert "EMULATED" in body["note"], body["note"]


def test_a_challenge_needs_a_session_that_can_be_bound(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, jti="")
    response = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": "user-1", "parameters": {"position_id": "pos-1"}},
    )
    assert response.status_code == 403, response.text
    assert "session_not_identifiable" in response.json()["detail"]["failed_checks"][0]


def test_the_challenge_route_refuses_when_step_up_is_off(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, mode="off")
    response = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": "user-1", "parameters": {"position_id": "pos-1"}},
    )
    assert response.status_code == 409, response.text
    assert "step_up_disabled" in response.json()["detail"]


def test_the_challenge_binds_the_action_from_the_ledger_not_the_body(monkeypatch, tmp_path):
    """The caller may not choose what the challenge is bound to.

    For an intervention the action comes from the derived binding, so a body
    naming a different action is refused rather than bound: if it were bound, the
    proof would look valid to its holder and be refused at execution, which is a
    worse failure than a clear 400.
    """
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]))
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]

    mismatch = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": "trading.operator_intervention.something_else", "intervention_id": intervention_id},
    )
    assert mismatch.status_code == 400, mismatch.text
    assert "action does not match" in mismatch.json()["detail"]
    assert iv.INTERVENTION_ACTION in mismatch.json()["detail"]

    # and the control: the canonical action is accepted, and the challenge says
    # which action it is bound to
    accepted = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": iv.INTERVENTION_ACTION, "intervention_id": intervention_id},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["action"] == iv.INTERVENTION_ACTION


def test_the_challenge_and_verify_routes_mint_a_proof_and_show_the_trail(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    service = _install_emulated_matcher(client, tmp_path)

    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": "user-1", "parameters": {"position_id": "pos-1"}},
    ).json()
    assert challenge["matcher"]["kind"] == "emulated"
    assert challenge["liveness"]["min_frames"] == 3

    verified = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "000000"},
    )
    assert verified.status_code == 403, verified.text
    assert "second_factor" in " | ".join(verified.json()["detail"]["failed_checks"])

    verified = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "135791"},
    )
    assert verified.status_code == 403, "the challenge was spent by the failed attempt above"

    fresh = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": "user-1", "parameters": {"position_id": "pos-1"}},
    ).json()
    minted = client.post(
        f"/api/superadmin/step-up/{fresh['challenge_id']}/verify",
        json={"nonce": fresh["nonce"], "frames": _frames(), "totp_code": "135791"},
    )
    assert minted.status_code == 200, minted.text
    proof = minted.json()["proof"]
    assert proof["matcher_kind"] == "emulated"

    trail = client.get(f"/api/superadmin/step-up/attempts/{fresh['challenge_id']}")
    assert trail.status_code == 200, trail.text
    body = trail.json()
    assert body["attempts_recorded"] >= 3  # liveness, face, second factor
    assert body["proof"] is not None and body["proof"]["proof_id"] == proof["proof_id"]
    assert service.store.counts()["proofs"] == 1


def test_another_operators_challenge_is_not_readable(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _install_emulated_matcher(client, tmp_path)
    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": "user-1", "parameters": {"position_id": "pos-1"}},
    ).json()
    client.acting_as["sub"] = "operator-b"  # type: ignore[attr-defined]
    response = client.get(f"/api/superadmin/step-up/attempts/{challenge['challenge_id']}")
    assert response.status_code == 403, response.text


def test_an_unknown_challenge_is_refused_by_name(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _install_emulated_matcher(client, tmp_path)
    response = client.post(
        "/api/superadmin/step-up/su_0000000000000000/verify",
        json={"nonce": "x", "frames": _frames(), "totp_code": "135791"},
    )
    assert response.status_code == 403, response.text
    assert "unknown_challenge" in " | ".join(response.json()["detail"]["failed_checks"])


# ── Control 6: the execute route accepts a bound proof, and only a bound one ─


def test_the_derived_binding_is_the_one_the_execute_route_checks(monkeypatch, tmp_path):
    """The pair that must agree, asserted directly rather than assumed.

    The challenge route derives the binding parameters from the intervention
    ledger; the execute route derives its own from the same event. If those two
    derivations ever drifted, every proof would refuse — so this pins them
    against each other, field for field, instead of discovering the drift in
    production.
    """
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]))
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]

    derived = su_api._derived_parameters(intervention_id, "operator-a")

    events = iv.intervention_store().history(intervention_id)
    requested = next(e for e in events if e["state"] == "requested")
    expected = iv._binding_parameters(
        str(requested["detail"]["account_user_id"]),
        str(requested["detail"]["position_id"]),
        str(requested["actor"]),
        str(requested["detail"]["reason"]),
    )
    assert derived == expected, (derived, expected)
    assert derived["action"] == iv.INTERVENTION_ACTION


def test_the_execute_route_spends_a_bound_proof_and_says_which_mechanism(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker)
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id)  # a second operator approves, as usual
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]

    service = _install_emulated_matcher(client, tmp_path)
    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": iv.INTERVENTION_ACTION, "intervention_id": intervention_id},
    )
    assert challenge.status_code == 200, challenge.text
    challenge = challenge.json()
    assert challenge["scope"] == "user-1", "the scope must be the account whose book is touched"

    minted = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "135791"},
    )
    assert minted.status_code == 200, minted.text
    proof = minted.json()["proof"]
    proof_id = proof["proof_id"]

    # The hashes on the proof are exactly the ones the execute route recomputes
    # from the ledger — asserted here, so a drift between the two derivations
    # fails this test rather than silently refusing every proof in production.
    derived = su_api._derived_parameters(intervention_id, "operator-a")
    assert proof["parameters_hash"] == parameters_hash(derived)
    assert proof["binding_hash"] == authorization_binding_hash(iv.INTERVENTION_ACTION, derived, "operator-a", "user-1")

    executed = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"step_up_proof": proof_id},
    )
    assert executed.status_code == 200, executed.text
    body = executed.json()
    assert body["state"] == "executed", body
    assert body["authorization_basis"] == "step_up_proof", body
    assert broker.close_calls == ["pos-1"]
    assert service.store.counts()["proofs_consumed"] == 1
    events = iv.intervention_store().history(intervention_id)
    executing = next(e for e in events if e["state"] == "executing")
    assert executing["detail"]["authorization_basis"] == "step_up_proof"
    assert executing["detail"]["approval_spent"] is False, "no approval was spent for this execution"


def test_a_replayed_proof_cannot_execute_twice(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker)
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id)
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]
    _install_emulated_matcher(client, tmp_path)

    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": iv.INTERVENTION_ACTION, "intervention_id": intervention_id},
    ).json()
    proof_id = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "135791"},
    ).json()["proof"]["proof_id"]

    first = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={"step_up_proof": proof_id}
    )
    assert first.status_code == 200, first.text
    replay = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={"step_up_proof": proof_id}
    )
    # 409 first: the intervention is no longer in the approved state, so the
    # second request never reaches the proof check (execute_intervention's
    # first refusal, "not_approved"). Both layers refuse it; the state check
    # is the one that answers.
    assert replay.status_code == 409, replay.text
    assert "not_approved" in replay.json()["detail"], replay.text
    assert len(broker.close_calls) == 1, broker.close_calls


def test_a_proof_minted_for_another_intervention_is_refused_at_execute(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1"), _Position("pos-2")])
    client = _client(monkeypatch, tmp_path, broker=broker)
    first_id = _request_intervention(client, position="pos-1").json()["intervention"]["intervention_id"]
    second_id = _request_intervention(client, position="pos-2").json()["intervention"]["intervention_id"]
    _approve(client, first_id)
    _approve(client, second_id)
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]
    _install_emulated_matcher(client, tmp_path)

    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": iv.INTERVENTION_ACTION, "intervention_id": second_id},
    ).json()
    proof_id = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "135791"},
    ).json()["proof"]["proof_id"]

    refused = client.post(f"/api/superadmin/trading/interventions/{first_id}/execute", json={"step_up_proof": proof_id})
    assert refused.status_code == 403, refused.text
    assert "step_up_proof_not_valid" in refused.json()["detail"]
    assert broker.close_calls == [], "nothing may reach the venue on a proof bound elsewhere"


def test_a_proof_for_another_operator_is_refused_at_execute(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id)
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]
    _install_emulated_matcher(client, tmp_path)

    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": iv.INTERVENTION_ACTION, "intervention_id": intervention_id},
    ).json()
    proof_id = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "135791"},
    ).json()["proof"]["proof_id"]

    client.acting_as["sub"] = "operator-c"  # type: ignore[attr-defined]
    refused = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={"step_up_proof": proof_id}
    )
    assert refused.status_code == 403, refused.text
    assert "step_up_proof_not_valid" in refused.json()["detail"]
    assert broker.close_calls == []


def test_a_proof_from_another_session_is_refused_at_execute(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker)
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id)
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]
    _install_emulated_matcher(client, tmp_path)

    challenge = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": iv.INTERVENTION_ACTION, "intervention_id": intervention_id},
    ).json()
    proof_id = client.post(
        f"/api/superadmin/step-up/{challenge['challenge_id']}/verify",
        json={"nonce": challenge["nonce"], "frames": _frames(), "totp_code": "135791"},
    ).json()["proof"]["proof_id"]

    # the same operator, a token from a different login
    client.acting_as["jti"] = "session-stolen"  # type: ignore[attr-defined]
    refused = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={"step_up_proof": proof_id}
    )
    assert refused.status_code == 403, refused.text
    assert "step_up_proof_not_valid" in refused.json()["detail"]
    assert broker.close_calls == []


def test_enforce_mode_refuses_an_approval_alone(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, mode="enforce")
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id).json()["approval_ref"]
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]

    refused = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={"approval_ref": approval_ref}
    )
    assert refused.status_code == 403, refused.text
    assert "step_up_proof_required" in refused.json()["detail"]
    assert broker.close_calls == [], "nothing may reach the venue when the required proof is absent"


def test_either_mode_still_honours_the_dual_control_approval(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, mode="either")
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id).json()["approval_ref"]
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]

    executed = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={"approval_ref": approval_ref}
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["authorization_basis"] == "approval", executed.json()


def test_off_mode_refuses_a_presented_proof_rather_than_ignoring_it(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, mode="off")
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id)
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]

    refused = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"step_up_proof": "sf_whatever"},
    )
    assert refused.status_code == 409, refused.text
    assert "step_up_disabled" in refused.json()["detail"]
    assert broker.close_calls == []


def test_an_execution_with_no_authorization_at_all_is_refused_by_name(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker)
    intervention_id = _request_intervention(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id)
    client.acting_as["sub"] = "operator-a"  # type: ignore[attr-defined]

    refused = client.post(f"/api/superadmin/trading/interventions/{intervention_id}/execute", json={})
    assert refused.status_code == 403, refused.text
    assert "authorization_missing" in refused.json()["detail"]
    assert broker.close_calls == []


def test_the_routes_are_superadmin_only_and_need_a_2fa_verified_token(monkeypatch, tmp_path):
    """Role and a 2FA-verified token, checked on the routes rather than assumed."""
    client = _client(monkeypatch, tmp_path)

    client.app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="operator-a", role="trader", two_factor_verified=True, jti="session-1a2b"
    )
    as_trader = client.get("/api/superadmin/step-up/status")
    # The token is authenticated (get_current_user is overridden), so a refusal
    # here can only be the role check: exactly 403, naming the role.
    assert as_trader.status_code == 403, as_trader.text
    assert "Role 'superadmin' required, caller has 'trader'" in as_trader.json()["detail"], as_trader.text

    client.app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="operator-a", role="superadmin", two_factor_verified=False, jti="session-1a2b"
    )
    without_2fa = client.get("/api/superadmin/step-up/status")
    # Right role, no proved factor: require_superadmin_2fa answers exactly 403.
    assert without_2fa.status_code == 403, without_2fa.text
    assert "2FA" in without_2fa.text or "two_factor" in without_2fa.text.lower(), without_2fa.text

    # and the control: a superadmin with a verified token gets in
    client.app.dependency_overrides[get_current_user] = lambda: _user()
    assert client.get("/api/superadmin/step-up/status").status_code == 200


def test_the_runbook_documents_the_two_round_trip(monkeypatch, tmp_path):
    """The operator path must exist as documentation, not only as code."""
    doc = Path(__file__).resolve().parents[2] / "docs" / "audit" / "STEP_UP_AUTHORIZATION.md"
    assert doc.exists(), "the step-up runbook ships with the mechanism"
    text = doc.read_text(encoding="utf-8")
    assert "/api/superadmin/step-up/challenge" in text
    assert "HOPEFX_STEP_UP" in text, "the policy switch must be documented"
    assert "emulated" in text.lower()
    assert "not a production" in text.lower()


def test_the_step_up_routes_are_reachable_in_the_assembled_app(monkeypatch):
    """Reachability, not resolution (X19).

    Every test above mounts the routers on a bare ``FastAPI()``, which is the
    right shape for the contract and proves nothing about whether a request gets
    to them in the app that ships: a route can resolve in the routing table and
    still be shadowed by whatever is mounted after it. So this asserts what an
    **unauthenticated** request receives from the assembled app — ``401`` from
    the auth dependency, which is only possible if the request reached the route
    — with the control for the control: a path no route claims must still answer
    the catch-all.
    """
    monkeypatch.setenv("STARTUP_GATE", "false")  # the startup gate answers 503 before auth runs
    # The CSRF middleware answers an unauthenticated POST with 403 BEFORE
    # routing, which would prove nothing about reachability. It reads this
    # switch per request, so turning it off here leaves the auth dependency's
    # 401 as the only answer a route that was reached can give.
    monkeypatch.setenv("CSRF_PROTECTION", "false")

    from app import app  # imported here: assembling the app is the point of this test

    paths = (
        "/api/superadmin/step-up/status",
        "/api/superadmin/step-up/challenge",
        "/api/v1/superadmin/step-up/status",
    )
    with TestClient(app) as client:
        for path in paths:
            response = client.get(path) if path.endswith("status") else client.post(path, json={})
            assert response.status_code == 401, (
                f"{path} answered {response.status_code}, not the auth dependency's 401 — "
                f"the route is shadowed by whatever is mounted after it: {response.text[:200]}"
            )
            assert response.json()["detail"] == "Not authenticated", response.text[:200]
        unclaimed = client.get("/api/superadmin/step-up/no-such-route-4f2a")
        # No step-up route has a single free segment, so nothing matches this
        # path under any method: exactly 404 (from the catch-all, or Starlette's
        # own not-found when the frontend is not built), never 405.
        assert unclaimed.status_code == 404, unclaimed.text[:200]
        assert unclaimed.status_code != 401, "the catch-all must not answer 401, or the checks above prove nothing"


# ── Control: the scope is part of the binding, so it is required ─────────────
#
# F-87, reproduced against the running platform while driving the F-84 page:
#
#     POST /api/superadmin/step-up/challenge
#     {"action":"trading.close_position","parameters":{"account_id":"acct_review","size":0.25}}
#     → 500 {"error":"Internal server error"}
#
# The traceback ended in `core/ai_tool_permissions.authorization_binding_hash:
# ValueError: scope is required`. The schema says `scope` is optional (default
# `""`), the interpreter of that schema cannot accept it, and the disagreement
# was reported as an unhandled crash in the middleware stack — the operator sees
# "Internal server error" for a request that was simply incomplete, and nothing
# in the response names the field to supply.
#
# The scope is not decoration: it is one of the four fields in the authority
# tuple the digest covers, so a challenge without one could not be bound to the
# account the operation applies to. It is required, and it is now refused by
# name — the same fail-closed shape as the parameters check beside it.


def test_a_challenge_with_parameters_and_no_scope_is_refused_by_name(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    response = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "parameters": {"account_id": "acct_review", "size": 0.25}},
    )

    assert response.status_code == 400, (
        f"a request with no scope answered {response.status_code}: {response.text[:300]}"
    )
    assert "scope is required" in response.text, response.text[:300]
    assert "Internal server error" not in response.text


def test_a_whitespace_scope_is_refused_the_same_way(monkeypatch, tmp_path):
    """`"   "` strips to the same nothing, and must not reach the digest."""
    client = _client(monkeypatch, tmp_path)
    response = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": "   ", "parameters": {"account_id": "acct_review"}},
    )

    assert response.status_code == 400, response.text[:300]
    assert "scope is required" in response.text


def test_a_challenge_with_a_scope_is_still_issued_and_bound_to_it(monkeypatch, tmp_path):
    """The control in the other direction: the guard must not refuse everything.

    The returned binding is asserted against the digest the executors recompute,
    which is the reason the scope cannot be optional: leave it out of the
    challenge and the proof would bind a different tuple than the operation.
    """
    client = _client(monkeypatch, tmp_path)
    scope = "acct_review"
    parameters = {"account_id": scope, "size": 0.25}
    response = client.post(
        "/api/superadmin/step-up/challenge",
        json={"action": ACTION, "scope": scope, "parameters": parameters},
    )

    assert response.status_code == 200, response.text[:300]
    body = response.json()
    assert body["scope"] == scope
    assert body["binding_hash"] == authorization_binding_hash(ACTION, parameters, "operator-a", scope)
