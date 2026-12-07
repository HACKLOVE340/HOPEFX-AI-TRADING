# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
api/copy_trading.py
====================
Copy Trading Management API — serves the frontend CopyTrading page.
Provides: /api/copy-trading/my-copies, /api/copy-trading/copies/{id}/pause|resume|stop
Connected to: social/advanced_copy_trading.py
"""

from __future__ import annotations

import logging

from api.error_details import unavailable_read

from fastapi import APIRouter, Depends, HTTPException, Query
from api.auth import TokenPayload

# ── F4-01b: the plan gate must exist on the side that counts ─────────────────
#
# `SubscriptionGate` in React and `PLAN_FEATURES` in TypeScript are UI
# affordances, not authorization: anyone with devtools can set the store's plan,
# and nothing stops a direct call carrying a valid free-tier token. The routes
# below depended on `get_current_user` alone, which checks *authentication* and
# never *plan*, so the advertised gate existed on neither side.
#
# Same defect, and the same sentence, as the one already fixed in api/nocode.py.
# Admin and superadmin bypass require_plan by design.
# Advertised in frontend/src/lib/subscription.ts as: copy-trading -> professional
from monetization.subscription import require_plan
from typing import Any

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/copy-trading", tags=["Copy Trading"])


def _get_copy_engine() -> Any:
    """Retrieve the copy trading engine from app state."""
    try:
        from core.app_state import app_state

        engine = getattr(app_state, "copy_trading_engine", None)
        if engine is None:
            # The process singleton, which is what ``init_social`` assigns to
            # app_state during a normal boot. This used to construct
            # ``AdvancedCopyTradingEngine`` from social/copy_trading_engine.py —
            # a different class with a different interface and none of the
            # methods this router calls, so the fallback path was guaranteed to
            # fail every request it served.
            from social import copy_trading_engine

            engine = copy_trading_engine
            app_state.copy_trading_engine = engine  # type: ignore[assignment]
        return engine
    except Exception as e:
        logger.warning(f"Copy trading engine init failed: {e}")
        return None


@router.get("/my-copies")
async def get_my_copies(user: TokenPayload = Depends(require_plan("professional"))) -> Any:
    """
    Retrieve all active copy trading subscriptions for the current user.
    Returns: list of copies with master trader info, performance, and settings.
    """
    engine = _get_copy_engine()
    if not engine:
        # The `except` below was repaired earlier for exactly this reason and the missing-engine
        # branch was left behind it: with no copy engine the platform has no record of allocations,
        # which is a different fact from "you are copying nobody". A follower reads the second one as
        # permission to start copying someone, and a user who sees "no copies" does not check that
        # their funded positions are still being mirrored.
        raise unavailable_read(
            "the copy allocations", RuntimeError("copy engine not initialised"), control="get_my_copies"
        )

    try:
        copies = await engine.get_user_copies(user_id=user.sub)
        return {"copies": copies, "total": len(copies)}
    except Exception as e:
        # Deliberately not an empty list. This handler used to swallow the
        # AttributeError from the missing engine method and answer
        # {"copies": [], "total": 0} — indistinguishable from "you follow
        # nobody", which is how a feature that could not work at all went
        # unnoticed. An empty list must mean the user has no copies.
        logger.error("Failed to list copies for %s: %s", user.sub, e)
        raise HTTPException(status_code=503, detail="Copy trading is unavailable") from e


@router.post("/copies/{copy_id}/pause")
async def pause_copy(copy_id: str, user: TokenPayload = Depends(require_plan("professional"))) -> Any:
    """Pause an active copy trading subscription."""
    engine = _get_copy_engine()
    if not engine:
        raise HTTPException(status_code=503, detail="Copy trading engine unavailable")

    try:
        result = await engine.pause_copy(copy_id, user_id=user.sub)
        return {"status": "paused", "copy_id": copy_id, **result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to pause: {e}") from e


@router.post("/copies/{copy_id}/resume")
async def resume_copy(copy_id: str, user: TokenPayload = Depends(require_plan("professional"))) -> Any:
    """Resume a paused copy trading subscription."""
    engine = _get_copy_engine()
    if not engine:
        raise HTTPException(status_code=503, detail="Copy trading engine unavailable")

    try:
        result = await engine.resume_copy(copy_id, user_id=user.sub)
        return {"status": "active", "copy_id": copy_id, **result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to resume: {e}") from e


@router.post("/copies/{copy_id}/stop")
async def stop_copy(copy_id: str, user: TokenPayload = Depends(require_plan("professional"))) -> Any:
    """Stop and remove a copy trading subscription permanently."""
    engine = _get_copy_engine()
    if not engine:
        raise HTTPException(status_code=503, detail="Copy trading engine unavailable")

    try:
        result = await engine.stop_copy(copy_id, user_id=user.sub)
        return {"status": "stopped", "copy_id": copy_id, **result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to stop: {e}") from e


@router.patch("/copies/{copy_id}/risk")
async def adjust_copy_risk(
    copy_id: str, payload: dict, user: TokenPayload = Depends(require_plan("professional"))
) -> Any:
    """
    Adjust risk settings for a copy trading subscription.
    Payload: { max_drawdown_pct, lot_multiplier, max_open_trades }
    """
    engine = _get_copy_engine()
    if not engine:
        raise HTTPException(status_code=503, detail="Copy trading engine unavailable")

    try:
        result = await engine.adjust_risk(copy_id, payload, user_id=user.sub)
        return {"status": "updated", "copy_id": copy_id, "settings": result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to adjust risk: {e}") from e


@router.get("/copies/{copy_id}/performance")
async def get_copy_performance(copy_id: str, user: TokenPayload = Depends(require_plan("professional"))) -> Any:
    """Get performance metrics for a specific copy subscription (must belong to the requesting user)."""
    engine = _get_copy_engine()
    if not engine:
        raise HTTPException(status_code=503, detail="Copy trading engine unavailable")

    try:
        perf = await engine.get_copy_performance(copy_id, user_id=user.sub)
        # Engine returns None when copy_id doesn't exist or belongs to another user
        if perf is None:
            raise HTTPException(
                status_code=404,
                detail=f"Copy subscription '{copy_id}' not found or does not belong to the requesting user",
            )
        return perf
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get performance: {e}") from e


@router.get("/masters")
async def get_master_traders(
    # "drawdown" was accepted here and is recorded nowhere — no profile, trade
    # or metric in this codebase carries a per-trader drawdown. It sorted by
    # nothing and the list came back in an arbitrary order that looked ranked.
    # Replaced with the two fields that are actually tracked.
    sort_by: str = Query("profit", pattern="^(profit|win_rate|followers|sharpe|trades)$"),
    limit: int = Query(20, ge=1, le=100),
) -> Any:
    """
    Get list of available master traders to copy.
    Sorted by the specified metric.
    """
    engine = _get_copy_engine()
    if not engine:
        # Two different facts used to share this page. With no engine the platform has no copy
        # service at all, which is not "there are no masters" — the ranking a follower acts on.
        raise unavailable_read(
            "the master trader list", RuntimeError("copy engine not initialised"), control="get_master_traders"
        )

    try:
        masters = await engine.get_master_traders(sort_by=sort_by, limit=limit)
        return {"masters": masters, "total": len(masters)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get master traders: {e}")
        raise unavailable_read("the master trader list", e, control="get_master_traders") from e
