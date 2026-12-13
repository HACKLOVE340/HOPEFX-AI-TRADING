# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Wires the vol-target trimmer (``risk/vol_target_trim.py``) to personal paper accounts.

Started at app startup only when ``VOL_TARGET_PAPER_ENABLED`` and
``VOL_TARGET_TRIM_PAPER_ENABLED`` are both true AND the process is plainly paper
(``TRADING_MODE=paper``, no live switch). Otherwise nothing is constructed.

It runs per isolated paper account, never on the shared engine book, once every
``VOL_TARGET_TRIM_MIN_INTERVAL_HOURS`` (default 4 h). Every trim is sent through
the existing partial-close handler (``api.trading.partial_close_position``), so it
gets the same broker-ack reading, accounting and venue-fault latches a manual
partial close gets.
"""

from __future__ import annotations

import asyncio
import logging
import time
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from risk import vol_target as vt
from risk import vol_target_trim as tr

logger = logging.getLogger(__name__)


def _personal_paper_broker(account: str) -> Any | None:
    from brokers.paper_trading import PaperTradingBroker
    from core.account_registry import get_account_registry

    broker = get_account_registry().peek(account)
    return broker if isinstance(broker, PaperTradingBroker) else None


def _kill_switch() -> str | None:
    from fastapi import HTTPException

    from api import trading

    try:
        trading._check_kill_switch()
    except HTTPException as exc:
        return str(exc.detail)[:120] or "active"
    except Exception as exc:  # cannot read the switch: an automatic order path stops
        return f"unreadable:{type(exc).__name__}"
    return None


def _halted(account: str) -> str | None:
    from fastapi import HTTPException

    from api import trading

    try:
        trading._check_trading_paused()
    except HTTPException as exc:
        return str(exc.detail)[:120] or "paused"
    except Exception as exc:
        return f"unreadable:{type(exc).__name__}"
    broker = _personal_paper_broker(account)
    if broker is None:
        return "no_personal_paper_account"
    personal = getattr(broker, "_personal_risk_manager", None)
    if personal is not None and getattr(personal, "_halt", False):
        return f"account_halted:{getattr(personal, '_halt_reason', '')}"
    platform = getattr(getattr(trading, "app_state", None), "risk_manager", None)
    if platform is not None and getattr(platform, "_halt", False):
        return f"platform_halted:{getattr(platform, '_halt_reason', '')}"
    return None


def _quote_problem(account: str, symbol: str) -> str | None:
    """The paper quote for ``symbol`` must be younger than the sizing tick-staleness limit."""
    from risk.manager import _MAX_TICK_STALENESS_S

    broker = _personal_paper_broker(account)
    if broker is None:
        return "no_personal_paper_account"
    stamps = getattr(broker, "_price_timestamps", {}) or {}
    stamp = None
    for key in (symbol, symbol[:3] + "_" + symbol[3:], symbol[:3] + "/" + symbol[3:]):
        if key in stamps:
            stamp = stamps[key]
            break
    if stamp is None:
        return "no_live_quote"
    age = time.time() - float(stamp)
    if not (age <= _MAX_TICK_STALENESS_S):
        return f"quote_age_{age:.0f}s"
    return None


def _invariant_problem(plan: tr.TrimPlan, account: str) -> str | None:
    from invariants.enforcement import enforce_pre_trade
    from risk.manager import _MAX_TICK_STALENESS_S

    broker = _personal_paper_broker(account)
    if broker is None:
        return "no_personal_paper_account"
    stamps = getattr(broker, "_price_timestamps", {}) or {}
    prices = getattr(broker, "market_prices", {}) or {}
    mid = prices.get(plan.symbol)
    signal = SimpleNamespace(
        symbol=plan.symbol,
        direction=plan.close_side,
        tick_mid=float(mid) if mid is not None else None,
        tick_ts=stamps.get(plan.symbol),
        timestamp=stamps.get(plan.symbol),
    )
    result = enforce_pre_trade(signal, now=time.time(), max_staleness_s=_MAX_TICK_STALENESS_S)
    return None if result.allowed else str(result.reason)


async def _partial_close(account: str, position_id: str, quantity: Decimal) -> str:
    from fastapi import HTTPException

    from api import trading

    try:
        await trading.partial_close_position(
            position_id,
            trading.PartialCloseRequest(quantity=float(quantity)),
            user=SimpleNamespace(sub=account, role="trader"),
        )
    except HTTPException as exc:
        return tr.classify_partial_close_status(exc.status_code)
    return tr.CONFIRMED


async def _positions(account: str) -> list[tr.TrimPosition]:
    broker = _personal_paper_broker(account)
    if broker is None:
        raise vt.VolTargetRefusal("no_personal_paper_account")
    from api.trading import _call_on

    return tr.known_positions(await _call_on(broker, "get_positions"))


async def _equity(account: str) -> float:
    broker = _personal_paper_broker(account)
    if broker is None:
        raise vt.VolTargetRefusal("no_personal_paper_account")
    from api.trading import _call_on

    info = await _call_on(broker, "get_account_info")
    value = info.get("equity") if hasattr(info, "get") else getattr(info, "equity", None)
    return float(value) if value is not None else float("nan")


async def _bars(symbol: str) -> Any:
    from api.trading import _vol_target_daily_bars

    return await _vol_target_daily_bars(symbol)


def build_gates() -> tr.TrimGates:
    return tr.TrimGates(
        kill_switch=_kill_switch,
        halted=_halted,
        quote=_quote_problem,
        invariants=_invariant_problem,
        partial_close=_partial_close,
        positions=_positions,
        equity=_equity,
        bars=_bars,
    )


async def run_once(state: tr.TrimState | None = None) -> dict[str, list[dict[str, Any]]]:
    """One cycle over every known personal paper account."""
    from core.account_registry import get_account_registry

    results: dict[str, list[dict[str, Any]]] = {}
    gates = build_gates()
    for account in get_account_registry().known_user_ids():
        if _personal_paper_broker(account) is None:
            continue
        try:
            results[account] = await tr.run_cycle(account, gates, state=state)
        except Exception:
            logger.exception("vol_target_trim: cycle failed for %s; nothing more is sent for it this cycle", account)
    return results


async def trim_loop() -> None:
    while True:
        if vt.trim_enabled() and vt.live_looking_reason() is None:
            await run_once()
        await asyncio.sleep(tr.min_interval().total_seconds())


def start_if_enabled(s: Any) -> asyncio.Task | None:
    """Start the loop only when both flags are on and the process is plainly paper (T23)."""
    if not vt.trim_enabled():
        return None
    why = vt.live_looking_reason()
    if why is not None:
        logger.warning("vol_target_trim: not started — the environment looks live (%s)", why)
        return None
    task = asyncio.create_task(trim_loop())
    tasks = getattr(s, "background_tasks", None)
    if isinstance(tasks, list):
        tasks.append(task)
    logger.info("vol_target_trim: started for personal paper accounts")
    return task
