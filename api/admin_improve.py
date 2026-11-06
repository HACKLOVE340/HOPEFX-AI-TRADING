"""Operator control for the AI self-improvement loop (ai/improve).

Backlog section 2, owner decision 2026-10-25: wire the loop to an operator route
rather than delete it. Until this module, the loop could run only when
`AI_IMPROVE_CYCLE_HOURS` was set at boot, and nothing in the app could show
whether it was running, halt it, or run one cycle on demand.

What this module does, and does not do:

* `GET  /api/admin/improve/status`  — is the schedule on, is it halted, is a
  patch generator configured. Reads state; writes nothing.
* `POST /api/admin/improve/run-once` — one cycle, now. It walks, files findings
  as proposals for two-approver review, and returns the report. It does not
  apply a patch. `run_cycle` still checks the halt switch and the budget.
* `POST /api/admin/improve/halt`    — set or clear the halt switch
  (`hopefx:ai:improve:halted`). Fails closed: with no Redis the switch cannot be
  written, and the route says so with 503.

Every write is hash-chain audited through `_log_superadmin_action`. Every route
requires superadmin with 2FA. The loop itself stays off unless the owner sets
`AI_IMPROVE_CYCLE_HOURS`; this route does not change that default.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ai.improve import cycle, patcher
from api.superadmin._shared import _log_superadmin_action, require_superadmin_2fa

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/improve", tags=["admin", "self-improvement"])


class HaltBody(BaseModel):
    halted: bool


async def _redis_or_none() -> Any | None:
    try:
        from cache.redis_client import get_redis

        return await get_redis()
    except Exception as exc:  # the route reports the absence; it does not crash
        logger.debug("admin_improve: Redis unavailable: %s", exc)
        return None


async def _status(redis: Any | None) -> dict[str, Any]:
    interval = cycle.interval_s()
    stop, why = await cycle.halted(redis)
    return {
        "scheduled": interval is not None,
        "interval_hours": (interval / 3600.0) if interval is not None else None,
        "schedule_env": cycle._ENV_VAR,
        "halted": stop,
        "reason": why,
        "redis_available": redis is not None,
        "patcher_configured": patcher.build_patcher() is not None,
        "max_proposals_per_cycle": cycle.MAX_PROPOSALS_PER_CYCLE,
    }


@router.get("/status")
async def improve_status(user: Any = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    """Whether the self-improvement loop is scheduled, halted, and able to author patches. Reads only."""
    return await _status(await _redis_or_none())


@router.post("/run-once")
async def improve_run_once(user: Any = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    """Run one self-improvement cycle now. Files proposals for two-approver review; applies nothing."""
    redis = await _redis_or_none()
    report = await cycle.run_cycle(redis=redis, patcher=patcher.build_patcher())
    summary = report.summary()
    _log_superadmin_action(user, "ai.improve.run_once", summary)
    return summary


@router.post("/halt")
async def improve_set_halt(body: HaltBody, user: Any = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    """Halt or resume the self-improvement loop. Refused with 503 when Redis is down."""
    redis = await _redis_or_none()
    if redis is None:
        raise HTTPException(
            status_code=503,
            detail="Redis is unavailable, so the halt switch cannot be written. The loop already stops when Redis is down.",
        )
    if body.halted:
        await redis.set(cycle.HALT_KEY, "1")
    else:
        await redis.delete(cycle.HALT_KEY)
    _log_superadmin_action(user, "ai.improve.halt" if body.halted else "ai.improve.resume", {"halted": body.halted})
    return await _status(redis)
