# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/superadmin/trading_interventions.py — the authorized action path (F-75).

``trading_oversight.py`` reads other people's books and says, deliberately, that
closing a position from an operator seat "is a separate decision with different
consequences, and it is not smuggled in here." This module is that separate
decision. It is not a flag on the read path; it is a workflow:

1. **`POST /trading/interventions`** — one operator asks. The request names the
   account, the position, and why. Nothing has happened to anybody's money.
2. **`POST /trading/interventions/{id}/approve`** — a **different** operator
   authorizes *that exact request*. Self-approval is refused by name, because a
   workflow one person can complete alone is not dual control.
3. **`POST /trading/interventions/{id}/execute`** — the approval is spent exactly
   once, immediately before the broker call, and then the book is **read back**.
   ``executed`` is reported only when the position is actually gone. If the
   broker acknowledged and the read-back failed, the answer is ``unknown`` —
   never "closed" (DEV-009).

Every step lands in the append-only intervention ledger (F-75's
``persistence/intervention_store.py``) and in the superadmin audit log. If the
ledger cannot be written, the step is refused: an intervention that cannot be
recorded is not one this platform performs.

**Reversals and limits, stated:**

* A refusal names the gate that refused, so the caller learns what to fix.
* The live-account gate defaults to **paper only**. ``HOPEFX_OPERATOR_INTERVENTIONS``
  may be ``off`` (refuse everything), unset (isolated paper accounts only), or
  ``live`` (a shared venue account may be touched). Acting on somebody's money at
  a live venue is not something a default should decide.
* ``require_superadmin_2fa`` is the dependency on every route. When the biometric
  step-up lands it attaches *here*, as an additional factor on the same seam —
  this module needs no change for that, which is why the dependency is named
  ``_require_intervention_authority`` rather than used inline.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import secrets
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload
from core.ai_tool_permissions import ApprovalRef, authorization_binding_hash, parameters_hash
from core.step_up import StepUpService, step_up_mode
from persistence.approval_store import ApprovalStorageError, DurableApprovalStore
from persistence.intervention_store import (
    DurableInterventionStore,
    InterventionStorageUnavailable,
)
from persistence.step_up_store import StepUpStorageUnavailable

from ._shared import _log_superadmin_action, _utcnow, require_superadmin_2fa

router = APIRouter()

#: The action name every binding is domain-separated by. Changing it invalidates
#: every outstanding approval, which is what a rename of a live action should do.
INTERVENTION_ACTION = "trading.operator_intervention.close_position"

#: How long an approval stays usable after a second operator grants it.
APPROVAL_TTL_SECONDS = 900.0


class InterventionRefusal(HTTPException):
    """A refusal that names the gate, so the caller knows what to fix."""

    def __init__(self, gate: str, detail: str, *, status_code: int = status.HTTP_403_FORBIDDEN) -> None:
        super().__init__(status_code=status_code, detail=f"{gate}: {detail}")
        self.gate = gate


def _require_intervention_authority(user: TokenPayload = Depends(require_superadmin_2fa)) -> TokenPayload:
    """Who may request, approve or execute an intervention.

    One seam on purpose: superadmin **and** a 2FA-verified token. The stepped-up
    proof is deliberately *not* here: it is asked for per action, at the execute
    route, because a per-session gate cannot tell a fresh proof from a replay of
    the session it was minted in. Every route below still depends on this
    function rather than on ``require_superadmin_2fa`` directly, so the session
    level of the check is a change in one place.
    """
    return user


# ── Configuration ────────────────────────────────────────────────────────────


def intervention_mode() -> str:
    """``off`` | ``paper`` | ``live`` — what this deployment may act on.

    Default is ``paper``: an isolated per-user paper account may be intervened
    on, the shared venue account may not. ``live`` has to be chosen by a human.
    """
    raw = (os.getenv("HOPEFX_OPERATOR_INTERVENTIONS") or "").strip().lower()
    if raw in {"off", "0", "false", "no", "disabled"}:
        return "off"
    if raw in {"live", "1", "true", "yes", "enabled"}:
        return "live"
    return "paper"


_STORE: DurableInterventionStore | None = None
_APPROVALS: DurableApprovalStore | None = None


def intervention_store() -> DurableInterventionStore:
    """The ledger, built once per process from the environment."""
    global _STORE
    if _STORE is None:
        _STORE = DurableInterventionStore.from_env()
    return _STORE


def approval_store() -> DurableApprovalStore:
    """The durable approval store the whole platform already uses."""
    global _APPROVALS
    if _APPROVALS is None:
        _APPROVALS = DurableApprovalStore.from_env()
    return _APPROVALS


def _step_up_service() -> StepUpService:
    """The step-up verifier, built once per process in `api.superadmin.step_up`.

    Imported inside the call rather than at module scope: `api.superadmin.step_up`
    imports this module inside its own function, and a module-level pair of
    imports between the two would be a cycle waiting for an import order to be
    wrong. One direction is lazy, and this is the direction that is only needed
    at request time.
    """
    from api.superadmin.step_up import step_up_service

    return step_up_service()


def reset_stores() -> None:
    """Drop the process-wide handles. Tests use this; production builds once."""
    global _STORE, _APPROVALS
    _STORE = None
    _APPROVALS = None


# ── Request bodies ───────────────────────────────────────────────────────────


class InterventionRequest(BaseModel):
    """A request to close one position on one named account.

    ``confirmation`` must equal the account being acted on — the operator types
    the account they are about to touch, so a wrong id in a URL bar is caught by
    the person who meant to type a different one. ``approval_ref`` is deliberately
    absent: an approval is granted to *this request*, by somebody else, after it
    exists.
    """

    account_user_id: str = Field(..., min_length=1, max_length=128)
    position_id: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(..., min_length=8, max_length=1000)
    confirmation: str = Field(..., min_length=1, max_length=128)


class ApprovalGrant(BaseModel):
    """A second operator authorizes the request they were shown."""

    note: str = Field(default="", max_length=500)


class ExecutionRequest(BaseModel):
    """Execute with the approval the second operator was given, or a step-up proof.

    ``approval_ref`` and ``step_up_proof`` are alternative ways to authorize the
    same operation: a second operator's approval (dual control), or a proof that
    the operator executing is present now, bound to this exact intervention
    (face plus the account's second factor). Which one is acceptable is the
    deployment's policy — see ``core.step_up.step_up_mode``.
    """

    approval_ref: str = Field(default="", max_length=256)
    step_up_proof: str = Field(default="", max_length=256)


# ── Helpers ──────────────────────────────────────────────────────────────────


def _intervention_id(account_user_id: str, position_id: str, requester: str) -> str:
    """A deterministic id for one request, so a retried POST is the same request.

    The nonce is not in the digest because the *id* has to be reproducible: an
    operator whose connection dropped must be able to find the request they
    already made rather than create a second one. Idempotency at the request
    layer, and single-use at the approval layer, is where the two protections
    belong.
    """
    digest = hashlib.sha256(
        "\x1f".join(("intervention", account_user_id, position_id, requester)).encode("utf-8")
    ).hexdigest()[:16]
    return f"iv-{digest}"


def _binding_parameters(account_user_id: str, position_id: str, requester: str, reason: str) -> dict[str, Any]:
    """Exactly the fields the approval is bound to.

    Any difference — a different account, a different position, a different
    requester — produces a different ``parameters_hash``, and the stored approval
    no longer matches. That is the property that makes an approval mean *this*
    intervention and not "an intervention".
    """
    return {
        "action": INTERVENTION_ACTION,
        "account_user_id": account_user_id,
        "position_id": position_id,
        "requester": requester,
        "reason_digest": hashlib.sha256(reason.encode("utf-8")).hexdigest(),
    }


def _event(intervention_id: str, state: str, actor: str, **detail: Any) -> None:
    """Append to the ledger, or refuse: an unrecorded intervention does not happen."""
    try:
        intervention_store().append(intervention_id=intervention_id, state=state, actor=actor, detail=detail)
    except InterventionStorageUnavailable as exc:
        raise InterventionRefusal(
            "ledger_unavailable",
            f"the intervention could not be recorded, so it was not performed ({exc})",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc


def _halts_in_force() -> list[str]:
    """Which trading halts are in force: the kill switch and the trading pause.

    Each is evaluated by the same function every order route uses
    (``risk.enforcement``), one condition at a time, and an unreadable state
    counts as a halt (fail-closed). These two, and only these two, may be stepped
    past by an intervention that is shown to only reduce exposure — owner
    decision: closing is allowed while the kill switch is active or trading is
    paused. The risk-manager availability gate is not one of them.
    """
    from risk.enforcement import enforce_kill_switch, enforce_trading_paused

    halts: list[str] = []
    for gate in (enforce_kill_switch, enforce_trading_paused):
        try:
            gate()
        except HTTPException as exc:
            halts.append(str(exc.detail))
        except Exception as exc:  # pylint: disable=broad-exception-caught
            halts.append(f"{gate.__name__} could not be evaluated: {type(exc).__name__}: {exc}")
    return halts


def _signed_size(position: Any) -> float | None:
    """``+quantity`` for a long, ``-quantity`` for a short, None when either is unknown."""
    from core.side import UnknownSideError, normalise_side

    try:
        side = normalise_side(getattr(position, "side", None))
    except UnknownSideError:
        return None
    quantity = getattr(position, "quantity", None)
    if isinstance(quantity, bool) or not isinstance(quantity, int | float):
        return None
    quantity = float(quantity)
    if not math.isfinite(quantity) or quantity <= 0:
        return None
    return quantity if side == "BUY" else -quantity


def _close_reduces_exposure(held: list[Any]) -> tuple[bool, str]:
    """Whether closing *held* can only take exposure toward zero, judged from the book.

    The route closes one named position in full: it sends no quantity, no side and
    no instrument, so the order it causes is the exact opposite of what the book
    holds. That is a reduction only when the book says unambiguously what is held
    — exactly one position with that id, a recognisable side and a finite positive
    size. Anything else cannot be shown to reduce exposure.
    """
    if len(held) != 1:
        return False, f"{len(held)} positions carry this id, so what a close does is ambiguous"
    position = held[0]
    signed = _signed_size(position)
    if signed is None:
        return False, (
            f"the held position's side {getattr(position, 'side', None)!r} or size "
            f"{getattr(position, 'quantity', None)!r} is not readable, so a close cannot be shown to reduce exposure"
        )
    if not str(getattr(position, "symbol", "") or ""):
        return False, "the held position names no instrument, so its exposure cannot be measured"
    return True, f"a full close of a held {'long' if signed > 0 else 'short'} of {abs(signed)}"


def _net_exposure(positions: list[Any], symbol: str) -> float | None:
    """The account's signed net size on *symbol*, or None if any position on it is unreadable."""
    total = 0.0
    for position in positions:
        if str(getattr(position, "symbol", "") or "") != symbol:
            continue
        signed = _signed_size(position)
        if signed is None:
            return None
        total += signed
    return total


def _current(intervention_id: str) -> dict[str, Any]:
    try:
        latest = intervention_store().latest(intervention_id)
    except InterventionStorageUnavailable as exc:
        raise InterventionRefusal(
            "ledger_unavailable", str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        ) from exc
    if latest is None:
        raise InterventionRefusal(
            "unknown_intervention",
            f"no intervention {intervention_id!r} was requested here; that is not a claim it never existed",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return latest


# ── The workflow ─────────────────────────────────────────────────────────────


@router.get("/trading/interventions", summary="Operator interventions, oldest decision first")
async def list_interventions(user: TokenPayload = Depends(_require_intervention_authority)) -> dict[str, Any]:
    """The queue and the state of the machine that gates it.

    The mode is reported, not implied: an operator can see whether this
    deployment may act on paper accounts only, on live accounts, or not at all.
    """
    try:
        # This read reconciles first, and it is the only read that writes: an
        # intervention left `executing` by a restart is corrected to `unknown`
        # here, so the queue an operator looks at never shows an attempt as
        # still running when the process that was running it is gone. Idempotent
        # after the first pass.
        reconciled = intervention_store().reconcile_after_restart()
        pending = intervention_store().pending()
    except InterventionStorageUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if reconciled:
        _log_superadmin_action(
            user,
            "trading.interventions.reconciled",
            {"interventions": [i["intervention_id"] for i in reconciled]},
        )
    _log_superadmin_action(user, "trading.interventions.list", {"pending": len(pending)})
    return {
        "pending": pending,
        "pending_count": len(pending),
        "reconciled_after_restart": [i["intervention_id"] for i in reconciled],
        "mode": intervention_mode(),
        "action": INTERVENTION_ACTION,
        "approval_ttl_seconds": APPROVAL_TTL_SECONDS,
        "dual_control": True,
        "note": (
            "A request is made by one operator and approved by a different one; the approval is "
            "bound to that exact account and position and is spent once."
        ),
        "checked_at": _utcnow().isoformat(),
    }


@router.get("/trading/interventions/{intervention_id}", summary="One intervention's full history")
async def get_intervention(
    intervention_id: str, user: TokenPayload = Depends(_require_intervention_authority)
) -> dict[str, Any]:
    """Every event, in order. There is no update path — corrections are events too."""
    try:
        events = intervention_store().history(intervention_id)
    except InterventionStorageUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if not events:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no intervention {intervention_id!r} was requested here",
        )
    _log_superadmin_action(user, "trading.intervention.read", {"intervention_id": intervention_id})
    return {"intervention_id": intervention_id, "events": events, "state": events[-1]["state"]}


@router.post("/trading/interventions", status_code=status.HTTP_201_CREATED, summary="Request one operator intervention")
async def request_intervention(
    body: InterventionRequest,
    user: TokenPayload = Depends(_require_intervention_authority),
) -> dict[str, Any]:
    """Ask to close one position on one named account. Nothing is closed here."""
    if intervention_mode() == "off":
        raise InterventionRefusal(
            "interventions_disabled",
            "operator interventions are switched off on this deployment "
            "(HOPEFX_OPERATOR_INTERVENTIONS=off); this route describes and refuses, it does not act",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if body.confirmation.strip() != body.account_user_id:
        raise InterventionRefusal(
            "confirmation_mismatch",
            "the confirmation must repeat the account being acted on exactly; it was given as "
            f"{body.confirmation.strip()!r} for account {body.account_user_id!r}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    intervention_id = _intervention_id(body.account_user_id, body.position_id, user.sub)

    existing = None
    try:
        existing = intervention_store().latest(intervention_id)
    except InterventionStorageUnavailable as exc:
        raise InterventionRefusal(
            "ledger_unavailable", str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        ) from exc
    if existing is not None and existing["state"] in {"requested", "approved"}:
        # A retried POST is the same request, not a second one.
        return {"intervention": existing, "created": False, "note": "this request already exists"}

    parameters = _binding_parameters(body.account_user_id, body.position_id, user.sub, body.reason)
    _event(
        intervention_id,
        "requested",
        user.sub,
        account_user_id=body.account_user_id,
        position_id=body.position_id,
        reason=body.reason,
        parameters_hash=parameters_hash(parameters),
        scope=body.account_user_id,
    )
    _log_superadmin_action(
        user,
        "trading.intervention.requested",
        {"intervention_id": intervention_id, "account_user_id": body.account_user_id, "position_id": body.position_id},
    )
    return {
        "intervention": _current(intervention_id),
        "created": True,
        "next": "a different superadmin with 2FA must approve it before it can be executed",
    }


@router.post(
    "/trading/interventions/{intervention_id}/approve", summary="Authorize that exact request (second operator)"
)
async def approve_intervention(
    intervention_id: str,
    body: ApprovalGrant,
    user: TokenPayload = Depends(_require_intervention_authority),
) -> dict[str, Any]:
    """Grant a one-use approval bound to the request's exact parameters."""
    current = _current(intervention_id)
    if current["state"] != "requested":
        raise InterventionRefusal(
            "not_awaiting_approval",
            f"this intervention is {current['state']!r}, and only a request awaiting a decision can be approved",
            status_code=status.HTTP_409_CONFLICT,
        )
    if user.sub == current["requested_by"]:
        raise InterventionRefusal(
            "self_approval",
            "the operator who requested an intervention cannot approve it; a workflow one person can "
            "complete alone is not dual control",
        )

    detail = current["detail"]
    account_user_id = str(detail.get("account_user_id") or "")
    position_id = str(detail.get("position_id") or "")
    requester = str(current["requested_by"])
    reason = str(detail.get("reason") or "")

    parameters = _binding_parameters(account_user_id, position_id, requester, reason)
    ref = ApprovalRef(
        ref=secrets.token_urlsafe(32),
        action=INTERVENTION_ACTION,
        parameters_hash=parameters_hash(parameters),
        requester=requester,
        scope=account_user_id,
        binding_hash=authorization_binding_hash(INTERVENTION_ACTION, parameters, requester, account_user_id),
        expires_at=time.time() + APPROVAL_TTL_SECONDS,
    )
    try:
        approval_store().issue(
            ref=ref.ref,
            action=ref.action,
            parameters_hash=ref.parameters_hash,
            requester=ref.requester,
            scope=ref.scope,
            binding_hash=ref.binding_hash,
            expires_at=ref.expires_at,
        )
    except (ApprovalStorageError, OSError) as exc:
        raise InterventionRefusal(
            "approval_not_stored",
            f"the approval could not be stored durably, so it was not granted ({exc})",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    _event(
        intervention_id,
        "approved",
        user.sub,
        approved_by=user.sub,
        note=body.note,
        approval_ref_digest=hashlib.sha256(ref.ref.encode("utf-8")).hexdigest()[:16],
        expires_at=ref.expires_at,
    )
    _log_superadmin_action(
        user,
        "trading.intervention.approved",
        {"intervention_id": intervention_id, "requested_by": requester, "account_user_id": account_user_id},
    )
    # The reference is returned to the approver, who hands it to the executor
    # out of band. It is not stored in the ledger: a spent approval's ref in a
    # readable table is a credential, and this ledger is read by more people
    # than the approval is meant for.
    return {
        "intervention_id": intervention_id,
        "state": "approved",
        "approval_ref": ref.ref,
        "expires_at": ref.expires_at,
        "note": "this approval is bound to this account and position and can be spent once",
    }


@router.post("/trading/interventions/{intervention_id}/execute", summary="Execute with the approved reference")
async def execute_intervention(
    intervention_id: str,
    body: ExecutionRequest,
    user: TokenPayload = Depends(_require_intervention_authority),
) -> dict[str, Any]:
    """Spend the approval, attempt the close, and report what was observed."""
    current = _current(intervention_id)
    if current["state"] != "approved":
        raise InterventionRefusal(
            "not_approved",
            f"this intervention is {current['state']!r}; only an approved request can be executed",
            status_code=status.HTTP_409_CONFLICT,
        )
    if intervention_mode() == "off":
        raise InterventionRefusal(
            "interventions_disabled",
            "operator interventions are switched off on this deployment",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    # Every binding field is read from the REQUEST event — never from the latest
    # event, and never from the caller. At this point the latest event is the
    # approval, whose detail deliberately holds only who approved it and when;
    # taking the account or position from it would make the binding depend on
    # whichever event happened to be written last.
    try:
        events = intervention_store().history(intervention_id)
    except InterventionStorageUnavailable as exc:
        raise InterventionRefusal(
            "ledger_unavailable", str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        ) from exc
    requested_event = next((e for e in events if e["state"] == "requested"), None)
    if requested_event is None:
        raise InterventionRefusal(
            "corrupt_ledger",
            "this intervention has no request event, so there is nothing to bind an approval to",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    requested_detail = requested_event["detail"]
    account_user_id = str(requested_detail.get("account_user_id") or "")
    position_id = str(requested_detail.get("position_id") or "")
    reason = str(requested_detail.get("reason") or "")
    requester = str(requested_event["actor"])
    if not account_user_id or not position_id:
        raise InterventionRefusal(
            "corrupt_ledger",
            "this intervention's request event does not name an account and a position",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    parameters = _binding_parameters(account_user_id, position_id, requester, reason)
    scope = account_user_id

    # ── Who authorizes this, and with what ──────────────────────────────────
    # Two mechanisms authorize the same operation, and the deployment chooses
    # between them (HOPEFX_STEP_UP):
    #   * an approval from a second operator — dual control, as it always was;
    #   * a step-up proof that the operator executing is present now, bound to
    #     this exact intervention's account, position, requester and reason.
    # A proof is always spent against the parameters derived from the ledger
    # above, never against anything the caller supplied, and a proof that is
    # presented but not valid is refused by name in every mode — a failed
    # biometric attempt must not be silently ignored on the way to the approval.
    mode = step_up_mode()
    proof_ref = (body.step_up_proof or "").strip()
    approval_ref = (body.approval_ref or "").strip()
    authorization_basis: str | None = None

    if proof_ref:
        if mode == "off":
            raise InterventionRefusal(
                "step_up_disabled",
                "this deployment has stepped-up authorization switched off (HOPEFX_STEP_UP=off), so a proof "
                "cannot be spent here; resubmit with the dual-control approval_ref the approver was given",
                status_code=status.HTTP_409_CONFLICT,
            )
        try:
            proof_spent = _step_up_service().consume_proof(
                proof_ref,
                user_ref=user.sub,
                session_ref=str(getattr(user, "jti", "") or ""),
                action=INTERVENTION_ACTION,
                parameters=parameters,
                scope=scope,
            )
        except StepUpStorageUnavailable as exc:
            raise InterventionRefusal(
                "step_up_unreadable",
                f"the step-up ledger could not be read, so nothing was executed ({exc})",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        if not proof_spent:
            raise InterventionRefusal(
                "step_up_proof_not_valid",
                "that step-up proof does not authorize this exact operation: it may be spent, expired, minted "
                "for another session or another operator, or bound to a different intervention — mint a new "
                "proof against this intervention, or resubmit with an approval_ref",
            )
        authorization_basis = "step_up_proof"
    elif mode == "enforce":
        raise InterventionRefusal(
            "step_up_proof_required",
            "this deployment requires a stepped-up proof for this action (HOPEFX_STEP_UP=enforce) and none was "
            "presented; an approval alone is not sufficient under this policy. Ask for a challenge at "
            "POST /api/superadmin/step-up/challenge and present its proof here",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if authorization_basis is None:
        if not approval_ref:
            raise InterventionRefusal(
                "authorization_missing",
                "no authorization was presented: this operation needs either an approval_ref from a second "
                "operator or a bound step_up_proof",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        binding_hash = authorization_binding_hash(INTERVENTION_ACTION, parameters, requester, scope)
        params_hash = parameters_hash(parameters)
        try:
            consumed = approval_store().consume(
                ref=approval_ref,
                action=INTERVENTION_ACTION,
                parameters_hash=params_hash,
                requester=requester,
                scope=scope,
                binding_hash=binding_hash,
                now=time.time(),
            )
        except (ApprovalStorageError, OSError) as exc:
            raise InterventionRefusal(
                "approval_unreadable",
                f"the approval store could not be read, so nothing was executed ({exc})",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        if not consumed:
            raise InterventionRefusal(
                "approval_not_valid",
                "that approval is not active for this exact account and position — it may be spent, "
                "expired, revoked, or bound to a different intervention",
            )
        authorization_basis = "approval"

    # ── Fail-closed pre-trade gates ────────────────────────────────────────
    # An intervention that closes a position is an order placement, and it
    # passes the same gates as every other order route — with one owner-decided
    # difference: the kill switch and the trading pause do not stop a close that
    # is shown, from the book, to only REDUCE exposure (`DELETE /positions/{id}`
    # and close-all already do not consult the kill switch, because closing
    # reduces risk). The halts are detected here and applied once the book has
    # been read, below; everything that cannot be shown to reduce exposure is
    # still refused under a halt. Authorization above is never exempted. The
    # risk-manager availability gate is not exempted either.
    from risk.enforcement import enforce_risk_manager

    halts = _halts_in_force()
    try:
        enforce_risk_manager()
    except Exception as exc:
        _event(
            intervention_id,
            "refused",
            user.sub,
            gate="pre_trade_halt",
            reason=str(exc),
        )
        if isinstance(exc, HTTPException):
            raise
        raise InterventionRefusal(
            "pre_trade_halt",
            f"trading is halted: {exc}",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    # From here the approval is spent. Every exit path records an outcome, which
    # is why the ledger write is not in a `finally` that could mask a refusal.
    _event(
        intervention_id,
        "executing",
        user.sub,
        executed_by=user.sub,
        approval_spent=authorization_basis == "approval",
        authorization_basis=authorization_basis,
        # A close under a halt is a recorded exemption, not a silent one.
        halts_in_force=halts,
    )

    from core.account_registry import get_account_registry

    resolution = await get_account_registry().resolve(account_user_id)
    if resolution.broker is None:
        _event(intervention_id, "refused", user.sub, gate="no_account", reason=resolution.reason)
        raise InterventionRefusal(
            "no_account",
            f"no broker holds an account for {account_user_id!r}: {resolution.reason or 'unspecified'}",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if not resolution.isolated and intervention_mode() != "live":
        _event(
            intervention_id,
            "refused",
            user.sub,
            gate="live_account_not_enabled",
            reason=resolution.reason,
        )
        raise InterventionRefusal(
            "live_account_not_enabled",
            "this account is not a per-user isolated account, so it is the deployment's own book at a "
            f"live venue ({resolution.reason or 'shared account'}); set HOPEFX_OPERATOR_INTERVENTIONS=live "
            "to allow an intervention there",
        )

    async def _positions() -> list[Any]:
        from api.trading import _call_on

        return await _call_on(resolution.broker, "get_positions") or []

    try:
        before = await _positions()
    except Exception as exc:
        _event(intervention_id, "refused", user.sub, gate="book_unreadable", reason=str(exc))
        raise InterventionRefusal(
            "book_unreadable",
            f"the account's positions could not be read, so nothing was closed ({exc})",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    held = [p for p in before if str(getattr(p, "id", getattr(p, "position_id", ""))) == position_id]
    if not held:
        _event(intervention_id, "refused", user.sub, gate="position_not_found", position_id=position_id)
        raise InterventionRefusal(
            "position_not_found",
            f"account {account_user_id!r} does not hold position {position_id!r}; there is nothing to close, "
            "and that is not a success",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    if halts:
        reduces, effect = _close_reduces_exposure(held)
        if not reduces:
            _event(
                intervention_id,
                "refused",
                user.sub,
                gate="pre_trade_halt",
                reason="; ".join(halts),
                effect=effect,
            )
            raise InterventionRefusal(
                "pre_trade_halt",
                f"trading is halted ({'; '.join(halts)}) and this intervention is not shown to only reduce "
                f"exposure: {effect}",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    symbol = str(getattr(held[0], "symbol", "") or "")
    held_signed = _signed_size(held[0]) if len(held) == 1 else None
    net_before = _net_exposure(before, symbol) if symbol else None

    from api.trading import _call_on

    try:
        reply = await _call_on(resolution.broker, "close_position", position_id)
    except Exception as exc:
        _event(intervention_id, "unknown", user.sub, stage="close_requested", error=f"{type(exc).__name__}: {exc}")
        _log_superadmin_action(
            user,
            "trading.intervention.attempted",
            {"intervention_id": intervention_id, "position_id": position_id, "outcome": "unknown"},
        )
        return {
            "intervention_id": intervention_id,
            "state": "unknown",
            "delivered": True,
            "observed_closed": None,
            "detail": (
                "the close was sent and the broker call raised, so whether the position is gone is "
                f"unmeasured: {type(exc).__name__}: {exc}"
            ),
        }

    # The broker's answer is read through the one rule every close route uses: an
    # explicit refusal means nothing is known to have changed; anything that is
    # not an explicit confirmation is not one, whatever the book says next.
    from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED, CancelOutcome, interpret_broker_ack

    ack = interpret_broker_ack(reply, CLOSE_CONFIRMED, CLOSE_REFUSED)
    if ack is CancelOutcome.REFUSED:
        _event(intervention_id, "refused", user.sub, gate="broker_refused", stage="close_refused")
        _log_superadmin_action(
            user,
            "trading.intervention.attempted",
            {"intervention_id": intervention_id, "position_id": position_id, "outcome": "broker_refused"},
        )
        raise InterventionRefusal(
            "broker_refused",
            "the broker refused the close; nothing is known to have changed. Check the account before retrying",
            status_code=status.HTTP_409_CONFLICT,
        )
    acknowledged = ack is CancelOutcome.CONFIRMED

    # Read the book back. The broker's acknowledgement is not the outcome.
    try:
        await asyncio.sleep(0)
        after = await _positions()
        still_held = [p for p in after if str(getattr(p, "id", getattr(p, "position_id", ""))) == position_id]
    except Exception as exc:
        _event(
            intervention_id,
            "unknown",
            user.sub,
            stage="closed_but_unread",
            broker_acknowledged=acknowledged,
            error=f"{type(exc).__name__}: {exc}",
        )
        _log_superadmin_action(
            user,
            "trading.intervention.attempted",
            {"intervention_id": intervention_id, "position_id": position_id, "outcome": "unknown"},
        )
        return {
            "intervention_id": intervention_id,
            "state": "unknown",
            "delivered": True,
            "observed_closed": None,
            "broker_acknowledged": acknowledged,
            "detail": (
                "the broker answered the close but the book could not be read back, so whether the "
                f"position is gone is unmeasured: {type(exc).__name__}: {exc}"
            ),
        }

    realized_pnl = None
    if isinstance(reply, dict):
        realized_pnl = reply.get("realized_pnl")
    elif reply is not None:
        realized_pnl = getattr(reply, "realized_pnl", None)

    # The id being gone is not enough: a "close" that reversed the position, or
    # left more exposure on the instrument than a full close leaves, is not a
    # close. The account's net size on the symbol must be exactly what removing
    # the held position leaves.
    net_after = _net_exposure(after, symbol) if symbol else None
    expected_after = (net_before - held_signed) if (net_before is not None and held_signed is not None) else None
    exposure_as_expected = (
        net_after is not None
        and expected_after is not None
        and abs(net_after - expected_after) <= 1e-9 * max(1.0, abs(net_before or 0.0))
    )

    if still_held:
        _event(
            intervention_id,
            "unknown",
            user.sub,
            stage="acknowledged_not_observed",
            broker_acknowledged=acknowledged,
            realized_pnl=realized_pnl,
        )
        outcome = "unknown"
        detail_text = (
            "the broker answered the close and the position is still in the book; the outcome is unmeasured from here"
        )
    elif not acknowledged:
        _event(
            intervention_id,
            "unknown",
            user.sub,
            stage="unconfirmed_answer",
            broker_acknowledged=False,
            realized_pnl=realized_pnl,
        )
        outcome = "unknown"
        detail_text = (
            "the position is absent from the book, but the broker's answer was not an explicit confirmation, "
            "so the close is not reported as executed"
        )
    elif not exposure_as_expected:
        _event(
            intervention_id,
            "unknown",
            user.sub,
            stage="exposure_not_as_expected",
            broker_acknowledged=True,
            realized_pnl=realized_pnl,
            symbol=symbol,
            net_before=net_before,
            net_after=net_after,
            expected_after=expected_after,
        )
        outcome = "unknown"
        detail_text = (
            f"the position id is gone, but the account's net size on {symbol or 'the instrument'} is "
            f"{net_after!r} where a full close leaves {expected_after!r}; a close that reversed or grew the "
            "position is not reported as executed"
        )
    else:
        _event(
            intervention_id,
            "executed",
            user.sub,
            stage="observed_closed",
            broker_acknowledged=True,
            realized_pnl=realized_pnl,
            positions_before=len(before),
            positions_after=len(after),
        )
        outcome = "executed"
        detail_text = "the position is absent from a fresh read of the account's book"

    _log_superadmin_action(
        user,
        "trading.intervention.executed",
        {
            "intervention_id": intervention_id,
            "account_user_id": account_user_id,
            "position_id": position_id,
            "requested_by": requester,
            "outcome": outcome,
            "authorization_basis": authorization_basis,
        },
    )
    return {
        "intervention_id": intervention_id,
        "state": outcome,
        "delivered": True,
        "observed_closed": (not still_held) and exposure_as_expected,
        "broker_acknowledged": acknowledged,
        "realized_pnl": realized_pnl,
        "positions_before": len(before),
        "positions_after": len(after),
        "detail": detail_text,
        "executed_by": user.sub,
        "requested_by": requester,
        # Which mechanism authorized this, so a reader does not have to infer it
        # from which reference happens to be spent.
        "authorization_basis": authorization_basis,
        "confirmed_at": datetime.now(UTC).isoformat(),
    }
