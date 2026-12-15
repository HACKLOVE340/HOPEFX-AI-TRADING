# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/superadmin/engine_limits.py — standing limits for live orders.

The engines trade too often for a person to approve each order, so their live orders
are checked against standing limits per strategy (``ai/authority/engine_limits.py``):
the symbols they may trade, a cap on one order, on the open position per symbol and
on the day's loss, until they expire. Manual live orders must also fit the limits
kept under the strategy ``manual``. With no limits in force, those live orders are
refused.

An admin proposes limits; approving them needs a TOTP code verified at that moment,
on top of the session's 2FA claim. The proposer cannot approve their own limits
(directive 16), except the pinned owner account under the solo-owner rule (ADR 0079,
accepted 2026-12-13) when ``HOPEFX_SOLO_OWNER_APPROVALS=on``. Revoking needs only the 2FA
session, because it only takes permission away. Every change is in the append-only
ledger (``persistence/engine_limit_store.py``) and the superadmin audit chain.

None of this enables live trading: the kill switch and the live deployment gates
still run first, and the limits apply only when ``HOPEFX_LIVE_ORDER_APPROVALS=on``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from ai.authority.live_order_queue import QueueRefusal
from api.auth import TokenPayload

from ._shared import _log_superadmin_action, require_superadmin_2fa

router = APIRouter()


class ProposeBody(BaseModel):
    strategy: str = Field(..., min_length=2, max_length=64)
    symbols: list[str] = Field(..., min_length=1, max_length=20)
    max_order_quantity: str = Field(..., max_length=32)
    max_open_quantity: str = Field(..., max_length=32)
    max_daily_loss: str = Field(..., max_length=32)
    ttl_hours: int = Field(..., ge=1, le=168)
    reason: str = Field(..., min_length=1, max_length=500)


class ApproveBody(BaseModel):
    totp_code: str = Field(..., min_length=6, max_length=8, description="A TOTP code from this account, now.")
    note: str = Field("", max_length=500)


class NoteBody(BaseModel):
    note: str = Field(..., min_length=1, max_length=500)


def _http(exc: QueueRefusal) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail={"gate": exc.gate, "detail": exc.message})


def _public(view: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in view.items() if k != "recorded_state"}


@router.get("/trading/engine-limits", summary="Standing limits for live orders, newest first")
async def list_engine_limits(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    from ai.authority import engine_limits as el
    from ai.authority.live_order_queue import queue_mode
    from ai.authority.solo_owner import solo_mode_on

    try:
        rows = await run_in_threadpool(el.list_proposals)
    except QueueRefusal as exc:
        raise _http(exc) from exc
    return {
        "mode": queue_mode(),
        "solo_owner_approvals": "on" if solo_mode_on() else "off",
        "proposals": [_public(r) for r in rows],
        "in_force": [_public(r) for r in rows if r["state"] == "approved"],
        "note": (
            "With live-order approvals on, a live engine order must fit the limits in force for its strategy, "
            "and a manual live order must fit the limits under 'manual'. No limits in force means those orders "
            "are refused. Limits expire; revoking ends them at once."
        ),
    }


@router.post("/trading/engine-limits", summary="Propose standing limits for one strategy")
async def propose_engine_limits(
    body: ProposeBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import engine_limits as el

    try:
        view = await run_in_threadpool(
            lambda: el.propose(
                proposer=str(user.sub),
                strategy=body.strategy,
                symbols=body.symbols,
                max_order_quantity=body.max_order_quantity,
                max_open_quantity=body.max_open_quantity,
                max_daily_loss=body.max_daily_loss,
                ttl_hours=body.ttl_hours,
                reason=body.reason,
            )
        )
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(
        user, "trading.engine_limits.proposed", {"proposal_id": view["id"], "strategy": view["strategy"]}
    )
    return {**_public(view), "audited": audited}


@router.post("/trading/engine-limits/{proposal_id}/approve", summary="Approve standing limits (fresh TOTP)")
async def approve_engine_limits(
    proposal_id: str, body: ApproveBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import engine_limits as el
    from core.step_up import _default_second_factor

    approver = str(user.sub)

    def _verify() -> tuple[bool, str]:
        return _default_second_factor(approver, body.totp_code)

    try:
        view = await run_in_threadpool(
            lambda: el.approve(proposal_id, approver=approver, note=body.note, verify_second_factor=_verify)
        )
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(
        user,
        "trading.engine_limits.approved",
        {
            "proposal_id": proposal_id,
            "strategy": view["strategy"],
            "proposed_by": view["proposed_by"],
            "self_approved": view["self_approved"],
        },
    )
    return {**_public(view), "audited": audited}


@router.post("/trading/engine-limits/{proposal_id}/reject", summary="Reject proposed standing limits")
async def reject_engine_limits(
    proposal_id: str, body: NoteBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import engine_limits as el

    try:
        view = await run_in_threadpool(el.reject, proposal_id, actor=str(user.sub), note=body.note)
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(user, "trading.engine_limits.rejected", {"proposal_id": proposal_id})
    return {**_public(view), "audited": audited}


@router.post("/trading/engine-limits/{proposal_id}/withdraw", summary="Withdraw your own proposed limits")
async def withdraw_engine_limits(
    proposal_id: str, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import engine_limits as el

    try:
        view = await run_in_threadpool(el.withdraw, proposal_id, actor=str(user.sub))
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(user, "trading.engine_limits.withdrawn", {"proposal_id": proposal_id})
    return {**_public(view), "audited": audited}


@router.post("/trading/engine-limits/{proposal_id}/revoke", summary="End standing limits now")
async def revoke_engine_limits(
    proposal_id: str, body: NoteBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import engine_limits as el

    try:
        view = await run_in_threadpool(el.revoke, proposal_id, actor=str(user.sub), reason=body.note)
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(
        user, "trading.engine_limits.revoked", {"proposal_id": proposal_id, "strategy": view["strategy"]}
    )
    return {**_public(view), "audited": audited}
