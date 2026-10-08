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
    total_trades: int
    win_rate: float | None  # None until 50+ trades
    avg_return_pct: float | None
    sharpe: float | None  # None until 50+ trades
    max_drawdown_pct: float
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
        points.append(
            EquityPoint(
                timestamp=ts_str, equity=round(eq, 4), drawdown=round(dd, 6), balance=round(eq, 4)
            )
        )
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
    started = (
        datetime.fromtimestamp(history[0][0], tz=UTC) if history else now - timedelta(seconds=1)
    )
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
async def account_equity_curve(user: TokenPayload = Depends(require_role("user"))):
    points, _ = await _personal_equity_and_trades(user.sub)
    return points


@router.get("/account", response_model=PublicPerformance)
async def account_performance(user: TokenPayload = Depends(require_role("user"))):
    points, closed = await _personal_equity_and_trades(user.sub)
    if not points:
        return PublicPerformance(
            total_trades=0,
            win_rate=None,
            avg_return_pct=None,
            sharpe=None,
            max_drawdown_pct=0,
            start_date="—",
            note="Personal account performance unavailable.",
        )
    initial = points[0].equity
    returns = [float(t.realized_pnl) / initial for t in closed] if initial > 0 else []
    sharpe = None
    if len(returns) >= 50:
        mean = sum(returns) / len(returns)
        std = math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))
        if std > 0:
            sharpe = round(mean / std * math.sqrt(252), 3)
    return PublicPerformance(
        total_trades=len(closed),
        win_rate=(
            round(sum(t.realized_pnl > 0 for t in closed) / len(closed) * 100, 1)
            if closed
            else None
        ),
        avg_return_pct=round(sum(returns) / len(returns) * 100, 4) if returns else None,
        sharpe=sharpe,
        max_drawdown_pct=round(abs(min(point.drawdown for point in points)) * 100, 3),
        start_date=points[0].timestamp[:10],
        note="Personal paper account. Trade count includes closed trades only; equity includes open P&L.",
    )


@router.get("/account/weekly")
async def account_weekly(user: TokenPayload = Depends(require_role("user"))):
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
        "max_drawdown_pct": round(
            abs(min((p.drawdown for p in weekly_points), default=0)) * 100, 3
        ),
        "best_trade_pnl": max(pnls) if pnls else None,
        "worst_trade_pnl": min(pnls) if pnls else None,
    }


async def _owned_trades(user_id: str) -> list[dict]:
    """Use the recent-trades ownership boundary for exports and breakdowns."""
    from api.trading import _query_trades, _trade_to_dict

    return [_trade_to_dict(t) for t in await _query_trades(user_id, None, 10000, 0)]


def _load_equity_curve() -> list[EquityPoint]:
    """
    Load equity curve from the live engine or DB trade history.

    Priority:
      1. Live HopeFXEngine fill history (most accurate — includes unrealised P&L)
      2. DB Trade table (persisted closed trades — used when engine is not running)
      3. Broker equity history (broker-reported snapshots)
      4. Empty list — frontend handles the empty case gracefully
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
        import asyncio as _asyncio2

        async def _fetch_closed_trades():
            from database.async_connection import _default_pool as _async_pool
            from database.repositories.trade_repository import TradeRepository as _TR

            if _async_pool is None:
                raise RuntimeError("Async DB pool not initialised")
            async with _async_pool.session() as _db:
                repo = _TR()
                return await repo.get_recent(_db, status="closed", limit=50000)

        try:
            try:
                _asyncio2.get_running_loop()
                _loop_running = True
            except RuntimeError:
                _loop_running = False
            if _loop_running:
                import concurrent.futures as _cf

                with _cf.ThreadPoolExecutor(max_workers=1) as _ex:
                    trades = _ex.submit(_asyncio2.run, _fetch_closed_trades()).result(timeout=10)
            else:
                trades = _asyncio2.run(_fetch_closed_trades())
        except Exception:
            trades = _asyncio2.run(_fetch_closed_trades())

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


def _db_trade_count() -> int:
    """Return the count of closed trades from the DB via TradeRepository, or 0 on error."""
    try:
        import asyncio as _asyncio3

        async def _count():
            from database.async_connection import _default_pool as _async_pool
            from database.repositories.trade_repository import TradeRepository as _TR

            if _async_pool is None:
                raise RuntimeError("Async DB pool not initialised")
            async with _async_pool.session() as _db:
                repo = _TR()
                return await repo.count_by_status(_db, status="closed")

        try:
            try:
                _asyncio3.get_running_loop()
                _loop_running3 = True
            except RuntimeError:
                _loop_running3 = False
            if _loop_running3:
                import concurrent.futures as _cf

                with _cf.ThreadPoolExecutor(max_workers=1) as _ex:
                    return _ex.submit(_asyncio3.run, _count()).result(timeout=5)
            else:
                return _asyncio3.run(_count())
        except Exception:
            return _asyncio3.run(_count())
    except Exception as exc:
        logger.debug("DB trade count failed: %s", exc)
    return 0


def _compute_public_stats(curve: list[EquityPoint]) -> PublicPerformance:
    """Compute honest public stats from the equity curve."""
    if not curve:
        db_count = _db_trade_count()
        return PublicPerformance(
            total_trades=db_count,
            win_rate=None,
            avg_return_pct=None,
            sharpe=None,
            max_drawdown_pct=0.0,
            start_date="—",
            note=(
                f"Engine not running. {db_count} closed trades in DB."
                if db_count > 0
                else "Paper trading not yet started. Deploy and run for 30+ days."
            ),
        )

    values = [p.equity for p in curve]

    # Max drawdown — use pre-computed drawdown field if available
    max_dd = abs(min((p.drawdown for p in curve), default=0.0))

    # Returns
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

    start_date = curve[0].timestamp[:10]  # ISO date portion

    note = (
        "Live paper trading results. Sharpe shown only after 50+ data points."
        if len(returns) >= 50
        else f"Accumulating data ({len(returns)}/50 points for Sharpe)."
    )

    return PublicPerformance(
        total_trades=len(returns),
        win_rate=(
            round(sum(1 for r in returns if r > 0) / len(returns) * 100, 1) if returns else None
        ),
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
):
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
async def public_performance():
    """
    Public (no auth required) performance summary.
    Sharpe ratio is only computed after 50+ data points to prevent
    misleading statistics from small samples.
    """
    import asyncio as _asyncio

    curve = await _asyncio.to_thread(_load_equity_curve)
    return _compute_public_stats(curve)


@router.post(
    "/weekly-report/generate",
    summary="Trigger weekly performance report generation",
)
async def generate_weekly_report(
    _user: TokenPayload = Depends(require_role("admin")),
):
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

        raise HTTPException(
            status_code=500, detail="Report generation failed — check server logs"
        ) from None


@router.get(
    "/weekly-report/latest",
    summary="Get the most recent weekly performance report",
)
async def get_latest_weekly_report(
    _user: TokenPayload = Depends(require_role("trader")),
):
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
):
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
async def performance_summary(_user: TokenPayload = Depends(require_role("user"))):
    """Authenticated account stats; the public route stays deployment-wide."""
    return await account_performance(user=_user)


@router.get("/weekly-reports", summary="List weekly reports (alias for /weekly-report/list)")
async def weekly_reports_list(_user: TokenPayload = Depends(require_role("trader"))):
    """List all generated weekly reports — alias used by performanceExtApi."""
    output_dir = _Path(__file__).parent.parent / "reports" / "output"
    reports = sorted(output_dir.glob("weekly_*.json"), reverse=True)
    return {"reports": [r.name for r in reports], "total": len(reports)}


@router.get("/trade-breakdown", summary="Trade breakdown by symbol, strategy, session")
async def trade_breakdown(
    _user: TokenPayload = Depends(require_role("user")),
    symbol: str | None = None,
    strategy: str | None = None,
):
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
async def performance_attribution(_user: TokenPayload = Depends(require_role("trader"))):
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
async def performance_metrics(_user: TokenPayload = Depends(require_role("user"))):
    """Alias for /summary — used by frontend performanceApi.getMetrics()."""
    return await account_performance(user=_user)


@router.get("/export", summary="Export personal performance as CSV, JSON or PDF")
async def export_performance(
    format: str = "csv",
    _user: TokenPayload = Depends(require_role("trader")),
):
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
        import asyncio as _asyncio4

        async def _fetch_all_trades():
            from database.async_connection import _default_pool as _async_pool
            from database.repositories.trade_repository import TradeRepository as _TR

            if _async_pool is None:
                raise RuntimeError("Async DB pool not initialised")
            async with _async_pool.session() as _db:
                repo = _TR()
                return await repo.get_recent(_db, limit=500)

        try:
            try:
                _asyncio4.get_running_loop()
                _loop_running4 = True
            except RuntimeError:
                _loop_running4 = False
            if _loop_running4:
                import concurrent.futures as _cf

                with _cf.ThreadPoolExecutor(max_workers=1) as _ex:
                    rows = _ex.submit(_asyncio4.run, _fetch_all_trades()).result(timeout=10)
            else:
                rows = _asyncio4.run(_fetch_all_trades())
        except Exception:
            rows = _asyncio4.run(_fetch_all_trades())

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
                status_str = (
                    raw_status.value if hasattr(raw_status, "value") else str(raw_status or "open")
                )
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
                            float(getattr(t, "exit_price", None))
                            if getattr(t, "exit_price", None) is not None
                            else None
                        ),
                        "realized_pnl": float(getattr(t, "realized_pnl", 0) or 0.0),
                        "commission": float(getattr(t, "commission", 0) or 0.0),
                        "status": status_str,
                        "strategy": getattr(t, "strategy", None) or "unknown",
                        "entry_time": (
                            entry_time.isoformat()
                            if hasattr(entry_time, "isoformat")
                            else str(entry_time or "")
                        ),
                        "exit_time": (
                            exit_time.isoformat()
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
