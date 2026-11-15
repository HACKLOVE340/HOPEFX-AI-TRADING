# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/performance.py
==================
Public and authenticated performance endpoints.

Routes
------
GET /api/performance/equity-curve   — equity curve time series (auth optional)
GET /api/performance/public         — public summary stats (no auth required)
"""

from __future__ import annotations

import asyncio

import logging
from datetime import UTC, datetime, timedelta
import math
from typing import Any
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/performance", tags=["Performance"])

from pathlib import Path as _Path

# ── models ────────────────────────────────────────────────────────────────────


class EquityPoint(BaseModel):
    timestamp: str  # ISO-8601 datetime string, e.g. "2025-01-15T14:30:00"
    equity: float  # Equity in account currency
    drawdown: float  # Drawdown as negative fraction, e.g. -0.05 = -5%
    balance: float  # Balance (same as equity when no open positions)


class PublicPerformance(BaseModel):
    """
    The published track record.

    `total_trades` counts **closed trades on record** — the same rows
    `/api/trading/trades?status=closed` lists. `equity_samples` counts the
    measurements the equity curve contributed (intervals between points). The
    two are different quantities and used to be the same number: the count was
    derived from the curve's length, so a flat baseline with no trades in the
    store published one "trade", and an account with 138 equity intervals and
    no closed trades published 138. Both are `int | None` because a store that
    could not be read is not a store that holds zero.
    """

    total_trades: int | None
    equity_samples: int | None = None
    win_rate: float | None  # absent without complete closed-trade outcomes
    avg_return_pct: float | None
    sharpe: float | None  # absent until 50+ usable return observations
    max_drawdown_pct: float | None  # None when there is no curve to measure
    start_date: str
    note: str


# ── helpers ───────────────────────────────────────────────────────────────────


def _build_equity_points(equity_values: list[tuple], starting: float) -> list[EquityPoint]:
    """Convert a list of (datetime_or_ts, equity_value) pairs into EquityPoint list with drawdown."""
    import datetime as _dt

    points: list[EquityPoint] = []
    peak = starting
    for ts_raw, eq_val in equity_values:
        eq = float(eq_val)
        peak = max(peak, eq)
        dd = (eq - peak) / peak if peak > 0 else 0.0  # negative fraction
        if hasattr(ts_raw, "isoformat"):
            ts_str = ts_raw.isoformat()
        elif isinstance(ts_raw, int | float):
            ts_str = _dt.datetime.fromtimestamp(float(ts_raw), tz=_dt.timezone.utc).isoformat()
        else:
            ts_str = str(ts_raw)
        points.append(EquityPoint(timestamp=ts_str, equity=round(eq, 4), drawdown=round(dd, 6), balance=round(eq, 4)))
    return points


def _with_opening_balance(pairs: list[tuple], starting: float) -> list[tuple]:
    """Prepend the opening balance to a per-trade equity series.

    Without it, N closed trades produce N points and therefore N-1 *returns* —
    and `total_trades` is derived from the returns' length, so the first closed
    trade displayed as zero and every count lagged by one. Measured 2026-10-08
    after a paper order filled and closed: `/api/trading/trades` carried the
    closed trade while `/api/performance/public` still said `total_trades: 0`.

    With it, each trade contributes exactly one return, which is what the
    percentage and win-rate arithmetic downstream already assumes.
    """
    if not pairs:
        return pairs
    first_ts = pairs[0][0]
    try:
        open_ts = first_ts - timedelta(seconds=1)
    except Exception:
        open_ts = first_ts
    return [(open_ts, starting), *pairs]


async def _personal_equity_and_trades(user_id: str) -> tuple[list[EquityPoint], list]:
    """Build an authenticated paper curve from the same book as /trading/trades.

    Historical points are closed outcomes, not shared-engine fills or another
    user's DB rows. The latest point marks open exposure at the current quote.
    """
    from core.account_registry import get_account_registry
    from execution.broker_call import call_broker

    resolution = await get_account_registry().resolve(user_id)
    broker = resolution.broker
    if not resolution.isolated or broker is None:
        # No ownership proof for a shared venue: never present its curve as a
        # particular user's money or count its fills as their closed trades.
        return [], []

    info = await call_broker(broker.get_account_info)
    closed = list(await call_broker(broker.get_closed_trades))
    closed.sort(key=lambda trade: trade.exit_time)
    now = datetime.now(UTC)
    history = await call_broker(broker.get_equity_history)
    started = datetime.fromtimestamp(history[0][0], tz=UTC) if history else now - timedelta(seconds=1)
    if closed:
        entry = closed[0].entry_time
        if entry.tzinfo is None:
            entry = entry.replace(tzinfo=UTC)
        started = min(started, entry - timedelta(seconds=1))
    if started >= now:
        started = now - timedelta(seconds=1)

    equity = float(broker.initial_balance)
    pairs: list[tuple[datetime, float]] = [(started, equity)]
    for trade in closed:
        equity += float(trade.realized_pnl)
        pairs.append((trade.exit_time, equity))
    pairs.append((now, float(info.equity)))
    points = _build_equity_points(pairs, float(broker.initial_balance))
    # Open positions change equity, not cash. The curve exposes both numbers.
    points[-1].balance = round(float(info.balance), 4)
    return points, closed


@router.get("/account/equity-curve", response_model=list[EquityPoint])
async def account_equity_curve(user: TokenPayload = Depends(require_role("user"))) -> Any:
    points, _ = await _personal_equity_and_trades(user.sub)
    return points


@router.get("/account", response_model=PublicPerformance)
async def account_performance(user: TokenPayload = Depends(require_role("user"))) -> Any:
    """
    This account's own record, counted from the same rows the trade list shows.

    The trade rows come from `_owned_trades()` — the same merged, de-duplicated
    broker-session-plus-ledger read `/api/trading/trades` serves. Counting the
    broker session alone made this surface report zero closed trades after a
    restart while the trade list still listed them; the merge is what fixed that
    complaint on the trades route, and it belongs on this reading of it too.
    The equity curve stays the broker's, because it is that account's live
    equity path — the payload says which is which instead of blending them.
    """
    points, _session_closed = await _personal_equity_and_trades(user.sub)
    merged = await _owned_trades(user.sub)
    closed = [t for t in merged if str(t.get("status") or "").lower() == "closed"]

    total_trades = len(closed)
    pnls = [float(t.get("realized_pnl") or 0.0) for t in closed]
    win_rate = round(sum(1 for pnl in pnls if pnl > 0) / total_trades * 100, 1) if total_trades else None

    if not points:
        return PublicPerformance(
            total_trades=total_trades,
            equity_samples=0,
            win_rate=win_rate,
            avg_return_pct=None,
            sharpe=None,
            max_drawdown_pct=None,
            start_date="—",
            note=(
                f"{total_trades} closed trades on record, the same rows /api/trading/trades lists. "
                if total_trades
                else "No closed trades on record. "
            )
            + "No equity curve for this account yet, so return, drawdown and Sharpe are absent.",
        )

    initial = points[0].equity
    returns = [pnl / initial for pnl in pnls] if initial > 0 else []
    sharpe = None
    if len(returns) >= 50:
        mean = sum(returns) / len(returns)
        std = math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))
        if std > 0:
            sharpe = round(mean / std * math.sqrt(252), 3)
    return PublicPerformance(
        total_trades=total_trades,
        equity_samples=len(returns),
        win_rate=win_rate,
        avg_return_pct=round(sum(returns) / len(returns) * 100, 4) if returns else None,
        sharpe=sharpe,
        max_drawdown_pct=round(abs(min(point.drawdown for point in points)) * 100, 3),
        start_date=points[0].timestamp[:10],
        note=(
            f"Personal paper account: {total_trades} closed trades, the same rows "
            "/api/trading/trades lists. Equity curve intervals are published as "
            "equity_samples, not as trades. Equity includes open P&L."
        ),
    )


@router.get("/account/weekly")
async def account_weekly(user: TokenPayload = Depends(require_role("user"))) -> Any:
    """Seven-day results from this account's closed trades."""
    points, closed = await _personal_equity_and_trades(user.sub)
    cutoff = datetime.now(UTC) - timedelta(days=7)
    weekly = [t for t in closed if t.exit_time >= cutoff]
    pnls = [float(t.realized_pnl) for t in weekly]
    weekly_points = [p for p in points if datetime.fromisoformat(p.timestamp) >= cutoff]
    return {
        "period": "Last 7 days",
        "net_pnl": round(sum(pnls), 2),
        "total_trades": len(pnls),
        "win_rate": round(sum(p > 0 for p in pnls) / len(pnls) * 100, 2) if pnls else None,
        "sharpe_ratio": None,
        "max_drawdown_pct": round(abs(min((p.drawdown for p in weekly_points), default=0)) * 100, 3),
        "best_trade_pnl": max(pnls) if pnls else None,
        "worst_trade_pnl": min(pnls) if pnls else None,
    }


async def _owned_trades(user_id: str) -> list[dict]:
    """Use the recent-trades ownership boundary for exports and breakdowns."""
    from api.trading import _query_trades, _trade_to_dict

    return [_trade_to_dict(t) for t in await _query_trades(user_id, None, 10000, 0)]


def _on_default_pool_loop(operation: Callable[[Any], Awaitable[Any]]) -> Any:
    """Read from a worker, scheduling the query on the pool's actual owner loop.

    Creating a new loop with asyncio.run() cannot make an existing engine's
    locks/connections belong to it. Blocking the owner while waiting for a
    worker is equally wrong: the pool query then cannot make progress. Routes
    offload these synchronous readers and this bridge refuses owner-loop use.
    """
    from database.async_connection import _default_pool

    pool = _default_pool
    owner = getattr(pool, "owner_loop", None)
    if pool is None or owner is None or owner.is_closed() or not owner.is_running():
        raise RuntimeError("Default DB pool or its owner loop is unavailable")
    try:
        current = asyncio.get_running_loop()
    except RuntimeError:
        current = None
    if current is owner:
        raise RuntimeError("A synchronous DB reader cannot block its owner loop; offload the reader")

    async def fetch() -> Any:
        async with pool.session() as session:
            return await operation(session)

    query = fetch()
    try:
        pending = asyncio.run_coroutine_threadsafe(query, owner)
    except BaseException:
        query.close()
        raise
    try:
        return pending.result(timeout=10)
    except BaseException:
        pending.cancel()
        raise


def _read_default_pool_trades(*, status: str | None = None, limit: int = 500) -> list[Any]:
    from database.repositories.trade_repository import TradeRepository

    async def fetch(session: Any) -> list[Any]:
        return list(await TradeRepository().get_recent(session, status=status, limit=limit))

    return _on_default_pool_loop(fetch)


def _db_public_trade_counts() -> tuple[int, int, int] | None:
    from database.repositories.trade_repository import TradeRepository

    try:
        return _on_default_pool_loop(TradeRepository().closed_performance_counts)
    except Exception as exc:
        logger.debug("DB closed-trade count unavailable: %s", exc)
        return None


def _load_equity_curve() -> list[EquityPoint]:
    """
    Load equity curve from the live engine or DB trade history.

    Priority:
      1. Live HopeFXEngine fill history (most accurate — includes unrealised P&L)
      2. DB Trade table (persisted closed trades — used when engine is not running)
      3. Broker equity history (broker-reported snapshots)
      4. Flat starting/current-capital baseline — not evidence of closed trades
    """
    import os as _os

    starting = float(_os.getenv("PAPER_STARTING_BALANCE", "100000"))

    # ── 1. Live engine fill history ───────────────────────────────────────────
    try:
        from core.app_state import app_state as _app_state

        engine = getattr(_app_state, "hopefx_engine", None)
        if engine is not None:
            fills = list(getattr(engine, "_fill_history", []))
            if fills:
                eng_start = float(getattr(engine, "_starting_equity", starting))
                equity = eng_start
                pairs = []
                for f in sorted(fills, key=lambda x: x.filled_at):
                    equity += float(getattr(f, "pnl", 0.0) or 0.0)
                    pairs.append((f.filled_at, equity))
                if pairs:
                    return _build_equity_points(_with_opening_balance(pairs, eng_start), eng_start)
    except Exception as exc:
        logger.debug("engine fill history load failed: %s", exc)

    # ── 2. DB Trade table via TradeRepository (closed trades) ────────────────
    try:
        trades = _read_default_pool_trades(status="closed", limit=50000)

        if trades:
            equity = starting
            pairs = []
            _dt_min = datetime.min
            for t in sorted(trades, key=lambda x: getattr(x, "exit_time", None) or _dt_min):
                equity += float(getattr(t, "realized_pnl", 0) or 0.0)
                pairs.append((getattr(t, "exit_time", None), equity))
            if pairs:
                return _build_equity_points(_with_opening_balance(pairs, starting), starting)
    except Exception as exc:
        logger.debug("DB trade history load failed: %s", exc)

    # ── 3. Broker equity history ──────────────────────────────────────────────
    try:
        from core.app_state import app_state as _app_state2

        broker = getattr(_app_state2, "broker", None)
        if broker and hasattr(broker, "get_equity_history"):
            history = broker.get_equity_history()
            if history:
                return _build_equity_points(history, starting)
    except Exception as exc:
        logger.debug("broker equity history load failed: %s", exc)

    # ── 4. No trade history yet — flat baseline at current/starting equity ─────
    # A fresh paper account has no closed trades; rather than leave the chart
    # blank ("Awaiting equity data…") indefinitely, render the starting capital
    # as a flat line so the user sees their account from day one.
    import datetime as _dt

    current_equity = starting
    try:
        from core.app_state import app_state as _app_state3

        engine = getattr(_app_state3, "hopefx_engine", None)
        if engine is not None:
            current_equity = float(getattr(engine, "_starting_equity", starting))
        broker = getattr(_app_state3, "broker", None)
        if broker is not None and hasattr(broker, "get_equity"):
            eq = broker.get_equity()
            if eq:
                current_equity = float(eq)
    except Exception as exc:
        logger.debug("baseline equity lookup failed: %s", exc)

    now = _dt.datetime.now(_dt.timezone.utc)
    baseline = [(now - _dt.timedelta(days=1), current_equity), (now, current_equity)]
    return _build_equity_points(baseline, current_equity)


def _db_trade_count() -> int | None:
    """
    Count of closed trades in the store, or **None** when it could not be read.

    None is not 0: a read that failed must not be published as "no trades",
    which is exactly the claim the landing page makes from this number. The
    pre-fix version returned 0 for both, so an unreachable database and an
    empty one were the same sentence.
    """
    pnls = _db_closed_trade_pnls()
    return None if pnls is None else len(pnls)


def _db_closed_trade_pnls() -> list[float | None] | None:
    """
    Realised P&L of every closed trade in the store, oldest first.

    Returns None when the store could not be read at all (no pool, no
    connection, repository error) — deliberately distinct from `[]`, which
    means the store answered and holds no closed trades. The rest of this
    module already reads trades this way (`_load_equity_curve` branch 2), so
    the published count and the account's own trade list come from one source.
    """
    try:
        trades = _read_default_pool_trades(status="closed", limit=50000)
        values = [getattr(t, "realized_pnl", None) for t in trades]
        return [
            float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
            for v in values
        ]
    except Exception as exc:
        logger.debug("DB closed-trade read failed: %s", exc)
        return None


_UNSET = object()  # distinguishes "caller injected nothing" from "store unreadable"


def _compute_public_stats(
    curve: list[EquityPoint],
    closed_trade_pnls: list[float | None] | object | None = _UNSET,
    closed_trade_counts: tuple[int, int, int] | object | None = _UNSET,
) -> PublicPerformance:
    """
    The published track record, computed from two separate quantities.

    * trades — read from the closed-trade store, never from the curve's length.
      The curve is one point per closed trade *in one of its four branches*; in
      the others it is a broker snapshot or the flat starting-balance baseline,
      so `len(curve) - 1` was reporting equity intervals as trades. The measured
      case (F-45): the endpoint published 138 trades while the store held 0.
    * samples — `equity_samples`, the intervals the curve contributed. Useful,
      and now named as what it is instead of masquerading as a trade count.

    `closed_trade_pnls` is injectable so a caller that already holds the rows
    (or a test) does not read the store twice; omitting it reads the store.
    None means the store could not be read, which is published as absent, not
    as zero.
    """
    if closed_trade_counts is _UNSET:
        if closed_trade_pnls is _UNSET:
            closed_trade_pnls = _db_closed_trade_pnls()
        if closed_trade_pnls is None:
            closed_trade_counts = None
        else:
            finite = [
                v
                for v in closed_trade_pnls  # type: ignore[attr-defined]
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            ]
            closed_trade_counts = (len(closed_trade_pnls), len(finite), sum(v > 0 for v in finite))  # type: ignore[arg-type]

    if closed_trade_counts is None:
        total_trades: int | None = None
        win_rate = None
        trades_note = "The closed-trade store could not be read, so the record is not measured."
    else:
        total_trades, measured, wins = closed_trade_counts  # type: ignore[misc]
        win_rate = round(wins / total_trades * 100, 1) if total_trades and measured == total_trades else None  # type: ignore[has-type]
        if total_trades and measured != total_trades:  # type: ignore[has-type]
            trades_note = f"{total_trades} closed trades on record, but only {measured} have finite realised P&L. Win rate is unmeasured."  # type: ignore[has-type]
        elif total_trades:
            trades_note = f"{total_trades} closed trades on record."
        else:
            trades_note = "No closed trades on record, so the win rate is not measured (blank, not 0%)."

    if not curve:
        if closed_trade_counts is None:
            head = "Engine not running. The closed-trade store could not be read."
        elif total_trades:
            head = f"Engine not running. {total_trades} closed trades in DB."
        else:
            head = "Engine not running. Paper trading not yet started; no closed trades in DB."
        return PublicPerformance(
            total_trades=total_trades,
            equity_samples=0,
            win_rate=win_rate,
            avg_return_pct=None,
            sharpe=None,
            max_drawdown_pct=None,
            start_date="—",
            note=f"{head} No equity measurements, so return, drawdown and Sharpe are absent.",
        )

    values = [p.equity for p in curve]

    # Max drawdown — use pre-computed drawdown field if available
    max_dd = abs(min((p.drawdown for p in curve), default=0.0))

    # Returns — period-over-period equity intervals, i.e. samples, not trades
    returns = []
    for i in range(1, len(values)):
        if values[i - 1] > 0:
            returns.append((values[i] - values[i - 1]) / values[i - 1])

    avg_ret = (sum(returns) / len(returns) * 100) if returns else None

    # Sharpe (annualised, daily returns assumed) — only after 50+ points
    sharpe = None
    if len(returns) >= 50:
        mean_r = sum(returns) / len(returns)
        variance = sum((r - mean_r) ** 2 for r in returns) / len(returns)
        std_r = math.sqrt(variance) if variance > 0 else 0
        if std_r > 0:
            sharpe = round((mean_r / std_r) * math.sqrt(252), 3)

    start_date = curve[0].timestamp[:10]  # ISO date portion; first measurement, not first trade

    note = (
        f"{trades_note} Equity curve contributes {len(returns)} measured intervals "
        "(equity_samples), which are not trades. start_date is the first equity "
        "measurement, not the first trade. "
        + (
            "Sharpe shown only after 50+ data points."
            if len(returns) >= 50
            else f"Accumulating data ({len(returns)}/50 points for Sharpe)."
        )
    )

    return PublicPerformance(
        total_trades=total_trades,
        equity_samples=len(returns),
        win_rate=win_rate,
        avg_return_pct=round(avg_ret, 4) if avg_ret is not None else None,
        sharpe=sharpe,
        max_drawdown_pct=round(max_dd * 100, 3),
        start_date=start_date,
        note=note,
    )


# ── routes ────────────────────────────────────────────────────────────────────


@router.get(
    "/equity-curve",
    response_model=list[EquityPoint],
    summary="Equity curve time series",
)
async def equity_curve(
    _user: TokenPayload = Depends(require_role("user")),
) -> Any:
    """
    Return the equity curve as a list of {time, value} points.
    Used by the dashboard equity chart and drawdown chart.
    Returns an empty list when no paper trading data is available yet.

    Requires any authenticated user.
    """
    import asyncio as _asyncio

    return await _asyncio.to_thread(_load_equity_curve)


@router.get(
    "/public",
    response_model=PublicPerformance,
    summary="Public performance summary",
)
async def public_performance() -> Any:
    """
    Public (no auth required) performance summary.
    Sharpe ratio is only computed after 50+ data points to prevent
    misleading statistics from small samples.
    """
    import asyncio as _asyncio

    curve = await _asyncio.to_thread(_load_equity_curve)
    counts = await _asyncio.to_thread(_db_public_trade_counts)
    return _compute_public_stats(curve, closed_trade_counts=counts)


@router.post(
    "/weekly-report/generate",
    summary="Trigger weekly performance report generation",
)
async def generate_weekly_report(
    _user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Manually trigger the weekly performance report.
    Generates JSON + HTML output in reports/output/ and sends email if configured.
    Normally runs automatically every Monday 08:00 UTC via APScheduler.
    """
    try:
        from reports.weekly_report import (
            WeeklyReportGenerator,
            _load_trade_data,
        )

        trades, equity_curve, starting_equity = await _load_trade_data()
        gen = WeeklyReportGenerator()
        report = gen.generate(trades, equity_curve, starting_equity)
        json_path = gen.save_json(report)
        gen.save_html(report)
        emailed = gen.send_email(report)

        return {
            "report_id": report.report_id,
            "week_end": report.week_end.isoformat(),
            "total_trades": report.total_trades,
            "net_pnl": report.net_pnl,
            "sharpe_ratio": report.sharpe_ratio,
            "max_drawdown_pct": report.max_drawdown_pct,
            "win_rate": report.win_rate,
            "json_path": str(json_path),
            "emailed": emailed,
        }
    except Exception as exc:
        logger.error("Weekly report generation failed: %s", exc)
        from fastapi import HTTPException

        raise HTTPException(status_code=500, detail="Report generation failed — check server logs") from None


@router.get(
    "/weekly-report/latest",
    summary="Get the most recent weekly performance report",
)
async def get_latest_weekly_report(
    _user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """
    Return the most recently generated weekly report as JSON.
    Returns 404 if no report has been generated yet.
    """
    import json as _json

    from fastapi import HTTPException
    from fastapi.responses import JSONResponse

    output_dir = _Path(__file__).parent.parent / "reports" / "output"
    reports = sorted(output_dir.glob("weekly_*.json"), reverse=True)
    if not reports:
        raise HTTPException(
            status_code=404,
            detail="No weekly reports generated yet. POST /api/performance/weekly-report/generate to create one.",
        )
    data = _json.loads(await asyncio.to_thread(reports[0].read_text))
    return JSONResponse(content=data)


@router.get(
    "/weekly-report/list",
    summary="List all generated weekly reports",
)
async def list_weekly_reports(
    _user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return a list of all generated weekly report filenames."""
    output_dir = _Path(__file__).parent.parent / "reports" / "output"
    reports = sorted(output_dir.glob("weekly_*.json"), reverse=True)
    return {
        "reports": [r.name for r in reports],
        "total": len(reports),
        "output_dir": str(output_dir),
    }


# ── Additional endpoints required by frontend ─────────────────────────────────


@router.get("/summary", summary="Authenticated account performance summary")
async def performance_summary(_user: TokenPayload = Depends(require_role("user"))) -> Any:
    """Authenticated account stats; the public route stays deployment-wide."""
    return await account_performance(user=_user)


@router.get("/weekly-reports", summary="List weekly reports (alias for /weekly-report/list)")
async def weekly_reports_list(_user: TokenPayload = Depends(require_role("trader"))) -> Any:
    """List all generated weekly reports — alias used by performanceExtApi."""
    output_dir = _Path(__file__).parent.parent / "reports" / "output"
    reports = sorted(output_dir.glob("weekly_*.json"), reverse=True)
    return {"reports": [r.name for r in reports], "total": len(reports)}


@router.get("/trade-breakdown", summary="Trade breakdown by symbol, strategy, session")
async def trade_breakdown(
    _user: TokenPayload = Depends(require_role("user")),
    symbol: str | None = None,
    strategy: str | None = None,
) -> Any:
    """Return trade counts and P&L grouped by symbol and strategy."""
    trades = await _owned_trades(_user.sub)
    by_symbol: dict = {}
    by_strategy: dict = {}
    by_session: dict = {
        "london": {"trades": 0, "pnl": 0.0},
        "new_york": {"trades": 0, "pnl": 0.0},
        "asian": {"trades": 0, "pnl": 0.0},
    }

    for t in trades:
        sym = t.get("symbol", "UNKNOWN")
        strat = t.get("strategy", "unknown")
        pnl = float(t.get("realized_pnl", 0.0) or 0.0)

        if sym not in by_symbol:
            by_symbol[sym] = {"symbol": sym, "trades": 0, "pnl": 0.0, "win_rate": 0.0, "wins": 0}
        by_symbol[sym]["trades"] += 1
        by_symbol[sym]["pnl"] += pnl
        if pnl > 0:
            by_symbol[sym]["wins"] += 1

        if strat not in by_strategy:
            by_strategy[strat] = {
                "strategy": strat,
                "trades": 0,
                "pnl": 0.0,
                "win_rate": 0.0,
                "wins": 0,
            }
        by_strategy[strat]["trades"] += 1
        by_strategy[strat]["pnl"] += pnl
        if pnl > 0:
            by_strategy[strat]["wins"] += 1

        # Session by hour
        entry_time = t.get("entry_time", "")
        try:
            hour = int(entry_time[11:13]) if len(entry_time) >= 13 else 12
            if 8 <= hour < 16:
                session = "london"
            elif 13 <= hour < 21:
                session = "new_york"
            else:
                session = "asian"
            by_session[session]["trades"] += 1
            by_session[session]["pnl"] += pnl
        except Exception:  # nosec B110  # noqa: S110
            pass

    # Compute win rates
    for d in list(by_symbol.values()) + list(by_strategy.values()):
        d["win_rate"] = round(d["wins"] / d["trades"], 4) if d["trades"] > 0 else 0.0
        d.pop("wins", None)

    return {
        "by_symbol": list(by_symbol.values()),
        "by_strategy": list(by_strategy.values()),
        "by_session": [{"session": k, **v} for k, v in by_session.items()],
        "total_trades": len(trades),
    }


@router.get("/attribution", summary="P&L attribution by factor")
async def performance_attribution(_user: TokenPayload = Depends(require_role("trader"))) -> Any:
    """Return only attribution backed by recorded trade provenance."""
    trades = await _owned_trades(_user.sub)
    total_pnl = sum(float(t.get("realized_pnl", 0.0) or 0.0) for t in trades)
    return {
        "total_pnl": round(total_pnl, 2),
        "by_signal_source": [],
        "by_regime": [],
        "note": "Signal and regime provenance is not recorded with these closed trades; attribution is unavailable.",
    }


@router.get("/metrics", summary="Performance metrics (alias for /summary)")
async def performance_metrics(_user: TokenPayload = Depends(require_role("user"))) -> Any:
    """Alias for /summary — used by frontend performanceApi.getMetrics()."""
    return await account_performance(user=_user)


@router.get("/export", summary="Export personal performance as CSV, JSON or PDF")
async def export_performance(
    format: str = "csv",
    _user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Export full trade history as CSV or JSON blob."""
    import csv
    import io
    from fastapi import HTTPException
    from fastapi.responses import StreamingResponse, JSONResponse, Response

    trades = await _owned_trades(_user.sub)
    if format == "json":
        return JSONResponse(content={"trades": trades, "total": len(trades)})
    if format == "pdf":
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen.canvas import Canvas

        output_pdf = io.BytesIO()
        pdf = Canvas(output_pdf, pagesize=letter)
        y = 750
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(40, y, "Paper trading: closed trades")
        y -= 30
        pdf.setFont("Helvetica", 9)
        for trade in trades:
            if y < 50:
                pdf.showPage()
                pdf.setFont("Helvetica", 9)
                y = 750
            line = (
                f"{trade['exit_time'][:19]}  {trade['symbol']}  {trade['side']}  "
                f"qty {trade['quantity']:g}  P&L {trade['realized_pnl']:.2f}"
            )
            pdf.drawString(40, y, line)
            y -= 15
        pdf.save()
        return Response(
            content=output_pdf.getvalue(),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=performance.pdf"},
        )
    if format != "csv":
        raise HTTPException(status_code=400, detail="Supported formats: csv, json, pdf")

    # CSV export
    output = io.StringIO()
    fieldnames = [
        "trade_id",
        "symbol",
        "side",
        "quantity",
        "entry_price",
        "exit_price",
        "realized_pnl",
        "commission",
        "status",
        "strategy",
        "entry_time",
        "exit_time",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for t in trades:
        writer.writerow(t)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=performance_export.csv"},
    )


def _load_trades() -> list[dict]:
    """Load trade history from engine or DB."""
    # 1. Live engine fill history
    try:
        from core.app_state import app_state

        engine = getattr(app_state, "hopefx_engine", None)
        if engine is not None:
            fills = list(getattr(engine, "_fill_history", []))
            if fills:
                return [
                    {
                        "trade_id": getattr(f, "fill_id", str(i)),
                        "symbol": getattr(f, "symbol", "XAUUSD"),
                        "side": getattr(f, "direction", "buy"),
                        "quantity": float(getattr(f, "quantity", 0.0)),
                        "entry_price": float(getattr(f, "fill_price", 0.0)),
                        "exit_price": None,
                        "realized_pnl": float(getattr(f, "pnl", 0.0) or 0.0),
                        "commission": float(getattr(f, "commission", 0.0) or 0.0),
                        "status": "closed",
                        "strategy": getattr(f, "strategy", "unknown"),
                        "entry_time": str(getattr(f, "filled_at", "")),
                        "exit_time": None,
                    }
                    for i, f in enumerate(fills)
                ]
    except Exception as exc:
        logger.debug("_load_trades engine: %s", exc)

    # 2. DB Trade table via TradeRepository — primary persistent source
    try:
        rows = _read_default_pool_trades(limit=500)

        if rows:
            result = []
            for t in rows:
                qty = (
                    getattr(t, "entry_quantity", None)
                    or getattr(t, "size", None)
                    or getattr(t, "quantity", None)
                    or 0.0
                )
                raw_status = getattr(t, "status", "open")
                status_str = raw_status.value if hasattr(raw_status, "value") else str(raw_status or "open")
                entry_time = getattr(t, "entry_time", None)
                exit_time = getattr(t, "exit_time", None)
                result.append(
                    {
                        "trade_id": getattr(t, "trade_id", None) or str(getattr(t, "id", "")),
                        "symbol": getattr(t, "symbol", None) or "UNKNOWN",
                        "side": getattr(t, "side", None) or "buy",
                        "quantity": float(qty or 0.0),
                        "entry_price": float(getattr(t, "entry_price", 0) or 0.0),
                        "exit_price": (
                            float(getattr(t, "exit_price", None))  # type: ignore[arg-type]
                            if getattr(t, "exit_price", None) is not None
                            else None
                        ),
                        "realized_pnl": float(getattr(t, "realized_pnl", 0) or 0.0),
                        "commission": float(getattr(t, "commission", 0) or 0.0),
                        "status": status_str,
                        "strategy": getattr(t, "strategy", None) or "unknown",
                        "entry_time": (
                            entry_time.isoformat() if hasattr(entry_time, "isoformat") else str(entry_time or "")  # type: ignore[union-attr]
                        ),
                        "exit_time": (
                            exit_time.isoformat()  # type: ignore[union-attr]
                            if hasattr(exit_time, "isoformat")
                            else (str(exit_time) if exit_time else None)
                        ),
                    }
                )
            return result
    except Exception as exc:
        logger.debug("_load_trades DB: %s", exc)

    # 3. In-process db_store fallback
    try:
        from api.db_store import db_get

        stored = db_get("performance:trades")
        if stored and isinstance(stored, list):
            return stored
    except Exception as exc:
        logger.debug("_load_trades db_store: %s", exc)

    return []
