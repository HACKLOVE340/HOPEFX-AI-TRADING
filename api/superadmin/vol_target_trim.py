# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Release a stopped vol-target trimmer (ADR 0072 D3; design s.9a).

A trim whose broker outcome is unknown suspends that account's trimmer until an
operator releases it. Two routes, both behind ``require_superadmin_2fa``:

* ``GET  /api/superadmin/risk/vol-target/trim/suspended`` lists the suspended
  accounts with why and when. An unreadable state file is a 503, never an
  empty list.
* ``POST /api/superadmin/risk/vol-target/trim/release`` releases one account.
  The actor is the authenticated principal, never a field (``extra="forbid"``).
  The audit row is written FIRST: if the chain will not take it, nothing is
  released (503). An account that is not suspended is a 404; a changed
  suspension after audit is a 409.

Releasing restarts trimming; it does not free unknown idempotency keys or verify
quiescence and reconciliation. Stop workers and reconcile every incident first.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from api.auth import TokenPayload

from ._shared import AuditUnavailable, require_superadmin_2fa, require_superadmin_audit

logger = logging.getLogger(__name__)

router = APIRouter()


class ReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(..., min_length=1, max_length=128)


def _state() -> Any:
    from risk.vol_target_trim import TrimState

    return TrimState()


@router.get("/risk/vol-target/trim/suspended")
async def list_suspended_trimmers(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    from risk.vol_target_trim import TrimStateUnreadable, health_status

    state = _state()
    try:
        names = state.suspended_accounts()
        if "<state unreadable>" in names:
            raise TrimStateUnreadable("state file unreadable")
        accounts = {a: state.suspended(a) for a in names}
    except TrimStateUnreadable as exc:
        raise HTTPException(status_code=503, detail="the trimmer state file cannot be read") from exc
    return {"suspended": accounts, "trimmer": health_status(state)}


@router.post("/risk/vol-target/trim/release")
async def release_suspended_trimmer(
    body: ReleaseBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict[str, Any]:
    from risk.vol_target_trim import TrimStateUnreadable

    state = _state()
    try:
        was = state.suspended(body.account)
    except TrimStateUnreadable as exc:
        raise HTTPException(status_code=503, detail="the trimmer state file cannot be read") from exc
    if not was:
        raise HTTPException(status_code=404, detail="that account's trimmer is not suspended")
    try:
        require_superadmin_audit(user, "vol_target_trim_release", {"account": body.account, "suspension": was})
    except AuditUnavailable as exc:
        raise HTTPException(status_code=503, detail="the audit record was not persisted; nothing was released") from exc
    try:
        released = state.release(body.account, str(user.sub), was)
    except (TrimStateUnreadable, OSError) as exc:
        raise HTTPException(status_code=503, detail="the trimmer state file cannot be written") from exc
    if not released:
        raise HTTPException(status_code=409, detail="suspension changed after audit; review it before retrying")
    logger.warning("vol_target_trim: account %s released by %s (was %s)", body.account, user.sub, was)
    return {"account": body.account, "released": True, "was": was}
