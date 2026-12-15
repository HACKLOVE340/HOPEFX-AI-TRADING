# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/superadmin/live_order_approvals.py — the second person's side of a live-order approval.

A trader asks for one exact live order at ``POST /api/trading/live-approvals``.
Here a **different** superadmin reads the queue, then approves or rejects that exact
request. Approving needs a TOTP code verified at that moment, on top of the session's
2FA claim (``require_superadmin_2fa``), because the claim survives token refresh. The
policy is ``ai/authority/live_order_queue.py``; the record is the append-only ledger
in ``persistence/live_order_approval_store.py``, and each decision is also written to
the superadmin audit chain.

Approving does not place an order and does not enable live trading: the order route
still runs the kill switch and the live deployment gates before it looks at the
approval, and the queue is off unless ``HOPEFX_LIVE_ORDER_APPROVALS=on``.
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


class ApproveBody(BaseModel):
    totp_code: str = Field(..., min_length=6, max_length=8, description="A TOTP code from this account, now.")
    note: str = Field("", max_length=500)


class RejectBody(BaseModel):
    note: str = Field(..., min_length=1, max_length=500)


def _http(exc: QueueRefusal) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail={"gate": exc.gate, "detail": exc.message})


def _public(view: dict[str, Any]) -> dict[str, Any]:
    """The request as the queue shows it. Nothing in it is a credential."""
    return {k: v for k, v in view.items() if k != "recorded_state"}


@router.get("/trading/live-order-approvals", summary="Live-order approval requests, newest first")
async def list_live_order_approvals(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    from ai.authority import live_order_queue as q

    try:
        rows = await run_in_threadpool(q.list_requests)
    except QueueRefusal as exc:
        raise _http(exc) from exc
    return {
        "mode": q.queue_mode(),
        "requests": [_public(r) for r in rows],
        "awaiting_decision": sum(1 for r in rows if r["state"] == "requested"),
        "note": (
            "Approving lets that account place exactly that order once, within 15 minutes, and only after the "
            "kill switch and the live deployment gates pass. You cannot approve your own request."
        ),
    }


@router.get("/trading/live-order-approvals/{request_id}", summary="One live-order approval request and its history")
async def get_live_order_approval(
    request_id: str, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import live_order_queue as q

    try:
        view = await run_in_threadpool(q.get_request, request_id)
    except QueueRefusal as exc:
        raise _http(exc) from exc
    if view is None:
        raise HTTPException(status_code=404, detail="approval request not found")
    return _public(view)


@router.post(
    "/trading/live-order-approvals/{request_id}/approve",
    summary="Approve one exact live order (second person, fresh TOTP)",
)
async def approve_live_order(
    request_id: str, body: ApproveBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import live_order_queue as q
    from core.step_up import _default_second_factor

    approver = str(user.sub)

    def _verify() -> tuple[bool, str]:
        return _default_second_factor(approver, body.totp_code)

    try:
        view = await run_in_threadpool(
            lambda: q.approve(request_id, approver=approver, note=body.note, verify_second_factor=_verify)
        )
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(
        user,
        "trading.live_order_approval.approved",
        {"request_id": request_id, "requested_by": view["requested_by"], "action": view["action"]},
    )
    return {**_public(view), "audited": audited}


@router.post("/trading/live-order-approvals/{request_id}/reject", summary="Reject one live-order request")
async def reject_live_order(
    request_id: str, body: RejectBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from ai.authority import live_order_queue as q

    try:
        view = await run_in_threadpool(q.reject, request_id, actor=str(user.sub), note=body.note)
    except QueueRefusal as exc:
        raise _http(exc) from exc
    audited = _log_superadmin_action(
        user,
        "trading.live_order_approval.rejected",
        {"request_id": request_id, "requested_by": view["requested_by"], "action": view["action"]},
    )
    return {**_public(view), "audited": audited}
