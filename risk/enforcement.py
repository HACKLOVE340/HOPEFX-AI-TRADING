# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""risk/enforcement.py
====================
Shared fail-closed pre-trade enforcement for every order route.

Every order route that places a trade — REST, GraphQL, gateway,
advanced orders, crypto billing — must pass through these gates before
the order reaches the broker. The semantics are **fail-closed**: if any
gate cannot be evaluated (the kill switch is unavailable, the pause
store is unreadable, the risk manager is None), the order is refused.

This module is intentionally import-light. It is called from request
handlers on the hot path, so it must not pull in heavy dependencies at
import time.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException, status

logger = logging.getLogger(__name__)


def enforce_kill_switch() -> None:
    """Refuse orders when the kill switch is active or cannot be read.

    Fail-closed: a kill switch that raises or returns None blocks the
    order with HTTP 503.
    """
    from kill_switch import kill_switch as switch

    try:
        if switch is None:
            raise RuntimeError("kill switch unavailable")
        active = switch.is_active()
    except Exception as exc:
        logger.error("Kill switch check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — kill switch check unavailable",
        ) from exc
    if active:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Trading halted — kill switch active: {switch.reason}",
        )


def enforce_trading_paused() -> None:
    """Refuse orders when an administrator has paused trading.

    Fail-closed: if the pause state cannot be read from the config
    store, the order is refused.
    """
    try:
        from core.config_store import config_store
    except Exception as exc:  # pragma: no cover
        logger.error("Trading pause check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — pause state unavailable",
        ) from exc

    if config_store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — no shared pause store is configured",
        )

    try:
        value, readable = config_store.get_with_status("engine_paused")
    except Exception as exc:
        logger.error("Trading pause check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — pause state unavailable",
        ) from exc

    if not readable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — pause state unavailable",
        )

    if str(value).strip() in ("1", "true", "yes", "on"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading paused by administrator — new orders refused",
        )


def enforce_risk_manager(app_state: Any = None) -> Any:
    """Return the active RiskManager or raise HTTP 503.

    Fail-closed: if the risk manager is not initialized or cannot be
    retrieved, the order is refused. This is the single gate that
    prevents an order from reaching the broker without risk evaluation.
    """
    if app_state is None:
        try:
            from core.app_state import app_state as _state

            app_state = _state
        except Exception as exc:
            logger.error("Risk manager unavailable — blocking order: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Trading halted — risk manager unavailable",
            ) from exc

    risk_manager = getattr(app_state, "risk_manager", None)
    if risk_manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — risk manager not initialised",
        )
    return risk_manager


def enforce_pre_trade_gates(app_state: Any = None) -> Any:
    """Run all fail-closed pre-trade gates in order.

    Order of enforcement (each is a hard block on failure):
      1. Kill switch — must be evaluated first; active = halt
      2. Trading paused — administrator soft halt
      3. Risk manager availability — must be initialised

    Returns the RiskManager instance when all gates pass.

    Raises HTTPException (503) if any gate fails. The caller should
    catch this and convert to an appropriate response.
    """
    enforce_kill_switch()
    enforce_trading_paused()
    return enforce_risk_manager(app_state)


def enforce_pre_trade_gates_safe(app_state: Any = None) -> tuple[bool, Any, str]:
    """Non-raising variant of enforce_pre_trade_gates.

    Returns (allowed, risk_manager_or_None, reason_if_blocked).
    Useful for routes that want to handle the refusal themselves
    (e.g. return a structured response rather than HTTP 503).
    """
    try:
        rm = enforce_pre_trade_gates(app_state)
        return True, rm, ""
    except HTTPException as exc:
        return False, None, str(exc.detail)
    except Exception as exc:
        logger.error("Unexpected error in pre-trade gates: %s", exc)
        return False, None, "Trading halted — pre-trade gate error"
