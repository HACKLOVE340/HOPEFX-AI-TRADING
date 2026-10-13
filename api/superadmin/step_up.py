# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Step-up authorization routes (face + the account's second factor, per action).

The mechanism and its limits are documented in `core/step_up.py`; this module is
its HTTP surface. Four properties shape the routes:

* A challenge is bound to **the session that asked for it and the exact
  operation**, so a proof cannot be replayed into a different session or reused
  for a different action.
* For an operator intervention the binding parameters are **derived from the
  request event in the ledger**, not taken from the caller — the operator proves
  the operation they are about to execute, not a description they typed.
* Every factor attempt is appended to the ledger, pass or fail, with the matcher
  that produced it. A refusal is the case somebody asks about later.
* The status route tells an operator, *before* they try, exactly which checks
  would refuse them — mode, matcher, whether a reference is enrolled — because a
  gate that only speaks on failure is a gate that wastes an operator's time.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload
from api.superadmin._shared import require_superadmin_2fa
from core.step_up import (
    LIVENESS_MIN_FRAMES,
    REQUIRED_FACTORS,
    StepUpRefusal,
    StepUpService,
    configured_matcher,
    emulated_path_enabled,
    measure_false_accept_rate,
    step_up_mode,
)
from infrastructure.logging import get_logger
from persistence.step_up_store import StepUpStorageUnavailable, StepUpStore

logger = get_logger(__name__)

router = APIRouter()

def intervention_action() -> str:
    """The action name the intervention execute route enforces.

    Read from `api.superadmin.trading_interventions` rather than repeated here:
    the challenge and the execution must bind the *same* string, and two literals
    that must agree have a way of stopping to agree. Domain-separated the same
    way that module separates its approval action, so a proof minted for one
    action can never be spent against another.
    """
    from api.superadmin.trading_interventions import INTERVENTION_ACTION

    return INTERVENTION_ACTION

_STORE: StepUpStore | None = None
_SERVICE: StepUpService | None = None


def step_up_store() -> StepUpStore:
    """The ledger, built once per process from the environment."""
    global _STORE
    if _STORE is None:
        _STORE = StepUpStore.from_env()
    return _STORE


def step_up_service() -> StepUpService:
    """The verifier, built once per process, with whatever matcher is configured."""
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = StepUpService(step_up_store(), matcher=configured_matcher())
    return _SERVICE


def reset_step_up() -> None:
    """Drop the process-wide handles. Tests use this; production builds once."""
    global _STORE, _SERVICE
    _STORE = None
    _SERVICE = None


# ── Request models ───────────────────────────────────────────────────────────


class ChallengeRequest(BaseModel):
    """Ask for a challenge bound to one operation."""

    action: str = Field(..., min_length=1, max_length=128)
    scope: str = Field(default="", max_length=256)
    intervention_id: str = Field(default="", max_length=128)
    parameters: dict[str, Any] | None = None


class VerifyRequest(BaseModel):
    """Answer a challenge: the nonce it issued, frames, and the account's code."""

    nonce: str = Field(..., min_length=1, max_length=256)
    frames: list[list[float]] = Field(..., min_length=1, max_length=64)
    totp_code: str | None = Field(default=None, max_length=16)


class EnrolRequest(BaseModel):
    """Enrol a reference. Available only where a matcher exists."""

    reference: list[float] = Field(..., min_length=1, max_length=4096)


def _refusal(failed_checks: list[str], detail: dict[str, Any] | None = None) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"failed_checks": failed_checks, "detail": detail or {}},
    )


def _derived_parameters(intervention_id: str, requester: str) -> dict[str, Any]:
    """Re-derive the binding exactly as the execute route will.

    The same fields, in the same shape, through the same helper the execute route
    uses for its approval binding — ``action``, ``account_user_id``,
    ``position_id``, ``requester`` and a digest of the reason. If either side of
    that pair changed shape, the two hashes would stop matching and every proof
    would refuse; that is the correct failure direction, and a test asserts the
    pair still agrees.
    """
    # Imported here, not at module scope: both modules need each other's action
    # constant and neither should drag the other's dependencies into import time.
    from api.superadmin.trading_interventions import _binding_parameters, intervention_store

    try:
        events = intervention_store().history(intervention_id)
    except StepUpStorageUnavailable as exc:  # pragma: no cover - store-specific error type
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"the intervention ledger could not be read ({exc})",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"the intervention ledger could not be read ({type(exc).__name__}: {exc})",
        ) from exc
    requested = next((e for e in events if e["state"] == "requested"), None)
    if requested is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no intervention {intervention_id!r} with a request event exists",
        )
    detail = requested["detail"]
    account_user_id = str(detail.get("account_user_id") or "")
    position_id = str(detail.get("position_id") or "")
    if not account_user_id or not position_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this intervention's request event does not name an account and a position",
        )
    # Exactly the fields, in exactly the shape, the execute route will re-derive
    # for its own check. Anything extra here — or anything missing — would make
    # every proof refuse, which is the correct failure direction but a waste of
    # an operator's time; a test asserts the two derivations agree.
    return _binding_parameters(
        account_user_id, position_id, str(requested["actor"]), str(detail.get("reason") or "")
    )


# ── Routes ───────────────────────────────────────────────────────────────────


@router.get("/step-up/status", summary="What this deployment would ask of you, before you try")
async def step_up_status(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    """Mode, matcher, and this operator's enrolment — the honest pre-flight."""
    service = step_up_service()
    matcher = service.matcher
    enrolled = None
    try:
        enrolled = step_up_store().reference(user.sub)
    except StepUpStorageUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    payload: dict[str, Any] = {
        "mode": step_up_mode(),
        "modes": {
            "off": "proofs are not accepted; an operator intervention needs the dual-control approval",
            "either": "an approval or a bound step-up proof authorizes the action",
            "enforce": "a bound step-up proof is required; an approval alone is refused",
        },
        "factors_required": list(REQUIRED_FACTORS),
        "matcher": {"name": matcher.name, "version": matcher.version, "kind": matcher.kind},
        "emulated_path_enabled": emulated_path_enabled(),
        "enrolled": enrolled is not None,
        "enrolled_kind": (enrolled or {}).get("kind"),
        "enrolled_at": (enrolled or {}).get("enrolled_at"),
        "liveness": {"min_frames": LIVENESS_MIN_FRAMES},
        "operator": user.sub,
    }
    if matcher.kind == "unconfigured":
        payload["would_refuse_with"] = (
            "biometric_matcher_not_configured — no face matcher is configured on this deployment, so the "
            "step-up path would refuse; use the dual-control approval, or set HOPEFX_STEP_UP_EMULATED=1 to "
            "exercise the flow for review (records it as emulated)"
        )
    elif enrolled is None:
        payload["would_refuse_with"] = (
            "no_enrolled_reference — enrol a reference for this account before a proof can be minted"
        )
    else:
        payload["would_refuse_with"] = None
    return payload


@router.post("/step-up/challenge", summary="Ask for a challenge bound to one operation")
async def create_challenge(
    body: ChallengeRequest,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    """Issue a short-lived challenge for ``body.action``.

    The parameters are derived from the ledger for an intervention, and taken
    from the caller otherwise. A caller who describes the wrong operation does
    not gain anything: the executing route re-derives the parameters itself and
    refuses a proof whose hash does not match.
    """
    if step_up_mode() == "off":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "step_up_disabled: HOPEFX_STEP_UP=off on this deployment, so no challenge is issued; the "
                "action's dual-control approval is the authorization here"
            ),
        )
    scope = body.scope.strip()
    action = body.action
    if body.intervention_id:
        parameters = _derived_parameters(body.intervention_id.strip(), user.sub)
        # The action is taken from the derived binding, not from the request body:
        # whatever the caller typed, the challenge is bound to the action the
        # execute route will check.
        action = str(parameters.get("action") or body.action)
        scope = scope or str(parameters.get("account_user_id") or "")
        if body.action != action:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"action does not match: an intervention challenge binds {action!r}, not {body.action!r}"
                ),
            )
    else:
        parameters = body.parameters or {}
        if not parameters:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "parameters are required when no intervention_id is given: a challenge is bound to the "
                    "exact operation, and an operation with no parameters is not one"
                ),
            )
        # F-87: the schema says `scope` is optional, the interpreter of that
        # schema cannot accept an empty one — `authorization_binding_hash`
        # includes it in the authority tuple — and the disagreement reached the
        # middleware stack as `ValueError: scope is required`, answered 500
        # `{"error":"Internal server error"}`. An operator reading that had no
        # way to know which field to supply. The scope is required for the same
        # reason the parameters are: without it the challenge would bind a
        # different tuple than the executing route re-derives.
        if not scope:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "scope is required when no intervention_id is given: the binding digest covers the account "
                    "the operation applies to, and a challenge without one is refused rather than bound to nothing"
                ),
            )
    try:
        return step_up_service().issue_challenge(
            user_ref=user.sub,
            session_ref=str(getattr(user, "jti", "") or ""),
            action=action,
            parameters=parameters,
            scope=scope,
        )
    except StepUpRefusal as exc:
        raise _refusal(exc.failed_checks, exc.detail) from exc
    except StepUpStorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"step_up_unreadable: {exc}",
        ) from exc


@router.post("/step-up/{challenge_id}/verify", summary="Answer a challenge with face frames and a TOTP code")
async def verify_challenge(
    challenge_id: str,
    body: VerifyRequest,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    """Run every required factor; issue a single-use proof only if all pass."""
    try:
        return step_up_service().verify(
            challenge_id,
            user_ref=user.sub,
            session_ref=str(getattr(user, "jti", "") or ""),
            nonce=body.nonce,
            frames=body.frames,
            totp_code=body.totp_code,
        )
    except StepUpRefusal as exc:
        raise _refusal(exc.failed_checks, exc.detail) from exc
    except StepUpStorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"step_up_unreadable: {exc}",
        ) from exc


@router.post("/step-up/enrol", summary="Enrol a reference (only where a matcher exists)")
async def enrol_reference(
    body: EnrolRequest,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    """Enrol this operator's reference, or refuse by name if no matcher is configured.

    Enrolment is the step that makes the step-up path satisfiable, and it is the
    step most likely to be taken casually — so it is explicit about which matcher
    it enrolled *against*, and it cannot pretend to be a production enrolment
    when the only matcher is the emulated one.
    """
    matcher = step_up_service().matcher
    if matcher.kind == "unconfigured":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "biometric_matcher_not_configured: there is no face matcher to enrol against on this "
                "deployment, so nothing was stored; configuring a matcher or setting "
                "HOPEFX_STEP_UP_EMULATED=1 for review are the two ways forward"
            ),
        )
    try:
        stored = step_up_store().enrol_reference(user.sub, body.reference, kind=matcher.kind)
    except StepUpStorageUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        "enrolled": True,
        "operator": user.sub,
        "kind": stored["kind"],
        "values": len(stored["reference"]),
        "enrolled_at": stored["enrolled_at"],
        "matcher": {"name": matcher.name, "version": matcher.version, "kind": matcher.kind},
        "note": (
            "this reference was enrolled against an EMULATED matcher, so any proof it produces is emulated "
            "evidence and not a production biometric verification"
            if matcher.kind == "emulated"
            else "this reference was enrolled against a configured matcher"
        ),
    }


@router.get("/step-up/attempts/{challenge_id}", summary="Every factor attempt for one challenge")
async def challenge_attempts(
    challenge_id: str,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    """The append-only trail: what was asked, what passed, what failed and why."""
    store = step_up_store()
    try:
        challenge = store.challenge(challenge_id)
        attempts = store.attempts(challenge_id)
    except StepUpStorageUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if challenge is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no step-up challenge {challenge_id!r} exists",
        )
    if str(challenge["user_ref"]) != user.sub:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="this challenge was issued to a different account",
        )
    # A proof exists only when every factor passed, and the newest one minted
    # from this challenge is reported; if the row cannot be read, that is
    # reported as unknown rather than as absence.
    try:
        proof = store.proof_for_challenge(challenge_id)
    except StepUpStorageUnavailable:
        proof = {"unknown": "the proof row could not be read; absence is not claimed"}
    return {
        "challenge_id": challenge_id,
        "action": challenge["action"],
        "scope": challenge["scope"],
        "factors_required": challenge["factors"],
        "issued_at": challenge["issued_at"],
        "expires_at": challenge["expires_at"],
        "challenge_consumed_at": challenge["consumed_at"],
        "attempts": attempts,
        "proof": proof,
        "attempts_recorded": len(attempts),
    }


@router.get("/step-up/emulation/measurement", summary="The measured behaviour of the emulated matcher")
async def emulation_measurement(
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    """False-accept and false-reject rates for the *emulated* matcher, measured now.

    Published because "emulated" is a claim that needs a number behind it, and
    because the number must be attributable: the response says which matcher was
    measured and that this is not a production measurement. A configured matcher
    publishes its own.
    """
    from core.step_up import EmulatedFaceMatcher, cosine_similarity

    matcher = EmulatedFaceMatcher()
    import random

    rng = random.Random(20261013)
    width = 64
    genuine = [rng.gauss(0, 1) for _ in range(width)]

    def _impostor() -> list[float]:
        return [rng.gauss(0, 1) for _ in range(width)]

    def _same_person(noise: float) -> list[float]:
        return [v + rng.gauss(0, noise) for v in genuine]

    impostors = [_impostor() for _ in range(200)]
    false_accept = measure_false_accept_rate(matcher, genuine, impostors)
    genuine_probes = [_same_person(0.05) for _ in range(200)]
    accepts = [matcher.match(genuine, probe) for probe in genuine_probes]
    false_reject = {
        "rejected": sum(1 for a in accepts if not a.accepted),
        "attempts": len(accepts),
        "false_reject_rate": sum(1 for a in accepts if not a.accepted) / len(accepts),
        "median_score": sorted(a.score for a in accepts)[len(accepts) // 2],
        "evidence_kind": "emulated-device",
    }
    # The number that matters for the claim "a repeated frame is not a person":
    # cosine similarity between two independently drawn probes.
    unrelated = cosine_similarity(genuine, _impostor())
    return {
        "matcher": f"{matcher.name}@{matcher.version}",
        "matcher_kind": matcher.kind,
        "threshold": matcher.threshold,
        "embedding_width": width,
        "false_accept": false_accept,
        "false_reject": false_reject,
        "unrelated_pair_similarity": round(unrelated, 6),
        "basis": (
            "measured against synthetic embeddings through the emulated matcher at this request; the emulated "
            "matcher is a review instrument, and enabling it is not a production biometric deployment"
        ),
    }
