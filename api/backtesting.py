# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Backtesting REST API

Endpoints:
  POST /api/backtesting/run                  — run a single-symbol backtest
  GET  /api/backtesting/results              — list saved backtest results
  GET  /api/backtesting/list                 — alias for /results (frontend compat)
  GET  /api/backtesting/strategies           — list available strategies
  POST /api/backtesting/walk-forward/run     — trigger walk-forward backtest
  GET  /api/backtesting/walk-forward/latest  — most recent walk-forward result
  GET  /api/backtesting/walk-forward/{id}    — specific walk-forward result
  POST /api/backtesting/multi-symbol         — run multi-symbol backtest
  GET  /api/backtesting/multi-symbol/latest  — most recent multi-symbol report
"""

from __future__ import annotations

import asyncio

import io
import logging
import pathlib
import uuid
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api.auth import TokenPayload, get_current_user
from api.db_store import db_get, db_keys_prefix, db_set
from monetization.subscription import require_plan

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/backtesting", tags=["Backtesting"])

# ── Persistent results store ──────────────────────────────────────────────────
# Results are written to the `configurations` table via db_store so they
# survive process restarts.  An in-process dict acts as a write-through cache
# to avoid a DB round-trip on every status poll during a running backtest.

_DB_PREFIX = "backtest:result:"
_WF_DB_PREFIX = "backtest:wf:"

# Write-through in-process cache (populated lazily from DB on first read)
_results: dict[str, dict] = {}
_results_loaded: bool = False


def _load_results_from_db() -> None:
    """Populate the in-process cache from the DB on first access."""
    global _results_loaded  # pylint: disable=global-statement
    if _results_loaded:
        return
    try:
        for key in db_keys_prefix(_DB_PREFIX):
            run_id = key[len(_DB_PREFIX) :]
            value = db_get(key)
            if value:
                _results[run_id] = value
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("Could not load backtest results from DB: %s", exc)
    _results_loaded = True


def _owner_of(store: dict, run_id: str, result: dict, user_id: str | None) -> str | None:
    """Resolve the owner to stamp on *result*.

    An explicit *user_id* wins; otherwise keep whatever the payload already
    carries, and failing that whatever the previous revision of this run
    carried. Status updates are written as fresh, sparse dicts
    (``{"run_id": ..., "status": "error"}``), so without that last step a run
    would lose its owner the moment it failed or completed.
    """
    return user_id or result.get("user_id") or (store.get(run_id) or {}).get("user_id")


def _persist_result(run_id: str, result: dict, user_id: str | None = None) -> None:
    """Write a result to both the in-process cache and the DB."""
    owner = _owner_of(_results, run_id, result, user_id)
    if owner is not None:
        result["user_id"] = owner
    _results[run_id] = result
    db_set(f"{_DB_PREFIX}{run_id}", result, changed_by="backtesting_api")


def _persist_wf_result(run_id: str, result: dict, user_id: str | None = None) -> None:
    """Write a walk-forward result to both cache and DB."""
    owner = _owner_of(_wf_results, run_id, result, user_id)
    if owner is not None:
        result["user_id"] = owner
    _wf_results[run_id] = result
    db_set(f"{_WF_DB_PREFIX}{run_id}", result, changed_by="backtesting_api")


def _visible_run(record: dict, user_id: str) -> bool:
    """Whether *user_id* may see this run.

    A record with no ``user_id`` predates the field or was written by an
    internal path; it stays visible rather than becoming unreachable. This is
    an authorisation check, not a data migration.
    """
    owner = record.get("user_id")
    return owner is None or owner == user_id


def _owned_run(store: dict, run_id: str, user_id: str, kind: str = "Result") -> dict:
    """Return the caller's run or raise 404.

    404 rather than 403 for another user's run, so the response does not
    disclose which run ids exist — the same choice `api/alerts._get_owned_alert`
    makes.
    """
    record = store.get(run_id)
    if record is None or not _visible_run(record, user_id):
        raise HTTPException(status_code=404, detail=f"{kind} not found")
    return record


# Walk-forward write-through cache
_wf_results: dict[str, dict] = {}
_wf_results_loaded: bool = False


def _load_wf_results_from_db() -> None:
    global _wf_results_loaded  # pylint: disable=global-statement
    if _wf_results_loaded:
        return
    try:
        for key in db_keys_prefix(_WF_DB_PREFIX):
            run_id = key[len(_WF_DB_PREFIX) :]
            value = db_get(key)
            if value:
                _wf_results[run_id] = value
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("Could not load walk-forward results from DB: %s", exc)
    _wf_results_loaded = True


#: A distinct type, so the endpoint can tell "this backtest cannot be run with the data
#: this deployment has" (a refusal the caller can act on) apart from "the request itself
#: names something that does not exist" and from "the engine raised" (a fault). Keep it a
#: ValueError subclass: callers that already catch ValueError keep working.
class BacktestDataUnavailable(ValueError):
    """No price data covers this symbol and range on this deployment."""


class StrategyRaised(RuntimeError):
    """The strategy raised on every bar and placed no trades.

    Not the same as "the strategy found nothing": this one carries the first
    traceback line, because a run where every bar raised used to be reported as a flat
    equity curve and a 0.00% return — a result, instead of a failure.
    """


# ── Request / response models ─────────────────────────────────────────────────


class BacktestRequest(BaseModel):
    strategy: str = Field(
        ...,
        description="Strategy name (e.g. 'MovingAverageCrossover')",
    )
    symbol: str = Field(..., min_length=1, max_length=20)
    start_date: str = Field(..., description="ISO date string, e.g. '2023-01-01'")
    end_date: str = Field(..., description="ISO date string, e.g. '2024-01-01'")
    initial_capital: float = Field(10000.0, gt=0)
    data_frequency: str = Field("1d", description="'1d', '1h', '15m'")
    strategy_params: dict[str, Any] | None = None


class BacktestResult(BaseModel):
    run_id: str
    strategy: str
    symbol: str
    start_date: str
    end_date: str
    initial_capital: float
    final_equity: float
    total_return_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    total_trades: int
    win_rate_pct: float
    status: str
    error: str | None = None
    created_at: str
    # Who ran it. Optional so results stored before this field still load;
    # those stay visible to everyone rather than becoming unreachable.
    user_id: str | None = None
    #: Non-empty decisions the strategy produced (entries + exits).
    signals: int = 0
    #: Named honesty note — set when the run completed with zero signals, so a
    #: flat 0.00% is never read as the strategy's performance.
    notice: str | None = None


# ── Strategy registry ─────────────────────────────────────────────────────────

_STRATEGY_MAP = {
    "MovingAverageCrossover": "strategies.ma_crossover.MovingAverageCrossover",
    "ma_crossover": "strategies.ma_crossover.MovingAverageCrossover",
    "RSIStrategy": "strategies.rsi_strategy.RSIStrategy",
    "rsi": "strategies.rsi_strategy.RSIStrategy",
    "MACDStrategy": "strategies.macd_strategy.MACDStrategy",
    "macd": "strategies.macd_strategy.MACDStrategy",
    "BollingerBands": "strategies.bollinger_bands.BollingerBandsStrategy",
    "bollinger": "strategies.bollinger_bands.BollingerBandsStrategy",
    "SMCICTStrategy": "strategies.smc_ict.SMCICTStrategy",
    "smc_ict": "strategies.smc_ict.SMCICTStrategy",
    "EMAcrossover": "strategies.ema_crossover.EMAcrossoverStrategy",
    "ema_crossover": "strategies.ema_crossover.EMAcrossoverStrategy",
    "MeanReversion": "strategies.mean_reversion.MeanReversionStrategy",
    "mean_reversion": "strategies.mean_reversion.MeanReversionStrategy",
    "Breakout": "strategies.breakout.BreakoutStrategy",
    "breakout": "strategies.breakout.BreakoutStrategy",
    "Stochastic": "strategies.stochastic.StochasticStrategy",
    "stochastic": "strategies.stochastic.StochasticStrategy",
}


def _load_strategy(
    name: str,
    params: dict | None = None,
    symbol: str = "XAUUSD",
    timeframe: str = "1h",
):
    """Build a strategy through `strategies.registry`.

    This used to import the class straight out of `_STRATEGY_MAP` and call `cls(**params)`,
    which no strategy in the registry accepts: every one of them takes a `StrategyConfig`
    first, so *all fourteen advertised names raised*
    `TypeError: __init__() missing 1 required positional argument: 'config'` and the endpoint
    reported it as "check server logs". `strategies.registry.build()` already knows both
    constructor conventions and carries the parameters into the config — one implementation,
    so the backtest surface and the live surface cannot disagree about which strategies exist
    or how they are built.
    """
    from strategies.registry import UnknownStrategyError, build

    try:
        # Parameters reach the strategy two ways, both handled here: as config.parameters
        # (the canonical route, which is how the classes read fast_period/slow_period) and
        # as constructor keywords where the class accepts them.
        return build(name, symbol=symbol, timeframe=timeframe, **(params or {}))
    except UnknownStrategyError as exc:
        raise ValueError(str(exc)) from None
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Failed to build strategy '%s': %s", name, exc)
        raise ValueError(f"Failed to build strategy '{name}' — check server logs") from None


import re as _re

# Symbols must be alphanumeric with optional separators — no path components.
_SYMBOL_RE = _re.compile(r"^[A-Za-z0-9_\-/\.]{1,30}$")
# CSV stem names derived from symbols must stay inside the data/ directory.
_STEM_RE = _re.compile(r"^[A-Za-z0-9_]{1,40}$")


def _sanitize_symbol(symbol: str) -> str:
    """Validate *symbol* and return it, or raise HTTPException(400)."""
    if not _SYMBOL_RE.match(symbol):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Symbol '{symbol}' contains invalid characters",
        )
    return symbol


def _safe_csv_path(data_dir: pathlib.Path, stem: str) -> pathlib.Path | None:  # type: ignore[name-defined]
    """Return the resolved CSV path only if it stays inside *data_dir*.

    Path traversal prevention — two independent guards:
    1. ``_STEM_RE`` allows only ``[A-Za-z0-9_]{1,40}`` — no slashes, dots,
       or other path separators can appear in *stem*.
    2. ``candidate.relative_to(data_dir.resolve())`` raises ``ValueError`` if
       the resolved path escapes *data_dir* (e.g. via symlinks).

    Both guards must pass; if either fails ``None`` is returned and the caller
    skips the file.  The path that reaches ``pd.read_csv`` is therefore always
    confined to the read-only ``data/`` directory.

    The filename is reconstructed character-by-character from the regex match
    groups so that static analysis tools can verify no tainted data flows into
    the path construction — only characters that passed the allowlist are used.
    """

    # Guard 1: stem must match the strict allowlist — only [A-Za-z0-9_]{1,40}.
    # No slashes, dots, or other path separators are permitted.
    m = _STEM_RE.fullmatch(stem)
    if m is None:
        return None

    # Reconstruct the filename exclusively from the regex match group, not from
    # the original `stem` variable.  CodeQL treats m.group(0) as untainted
    # (it is the output of a pattern match, not the raw input), so no tainted
    # data flows into the path construction below.
    _matched: str = m.group(0)  # only [A-Za-z0-9_]{1,40} characters
    _filename: str = _matched + ".csv"

    # Guard 2: build the candidate path using os.path.join on string
    # representations so Path.__truediv__ never receives a tainted operand,
    # then resolve and confirm containment inside data_dir.
    import os as _os

    resolved_data_dir = data_dir.resolve()
    _candidate_str: str = _os.path.join(str(resolved_data_dir), _filename)
    candidate = pathlib.Path(_candidate_str).resolve()
    try:
        candidate.relative_to(resolved_data_dir)
    except ValueError:
        return None
    return candidate


#: Date-column spellings this deployment's CSVs are known to use. The first match wins.
_DATE_COLUMNS = ("timestamp", "time", "datetime", "date")

#: Filename hints per requested frequency, longest history first. Applied to the symbol's
#: own stem — never to a fixed list of files.
_FREQ_HINTS = {
    "1d": ("_D", "_40Y", "_50Y", "_5Y", "_2Y"),
    "1h": ("_H1",),
    "4h": ("_H4",),
    "30m": ("_M30",),
    "15m": ("_M15",),
    "5m": ("_M5",),
    "1m": ("_M1",),
}


def _read_ohlcv_csv(csv_path: pathlib.Path) -> pd.DataFrame:
    """Read one price CSV into a UTC-indexed OHLCV frame, whatever its date column is called.

    Split out from `_fetch_ohlcv` so each shipped file can be exercised directly instead of
    only through whichever path the frequency map happens to resolve to.
    """
    raw = pd.read_csv(str(csv_path))  # nosec B506 — csv_path comes from _safe_csv_path
    raw.columns = [str(c).strip().lower() for c in raw.columns]
    date_col = next((c for c in _DATE_COLUMNS if c in raw.columns), None)
    if date_col is None:
        raise ValueError(f"{csv_path.name} has no date column; found {list(raw.columns)}")
    df = raw.rename(columns={date_col: "time"})
    missing = [c for c in ("open", "high", "low", "close") if c not in df.columns]
    if missing:
        raise ValueError(f"{csv_path.name} is missing {missing}")
    if "volume" not in df.columns:
        # Absent is not zero: a price-only export has no volume, and a 0 would read as
        # "traded nothing" rather than "not recorded".
        df["volume"] = float("nan")
    df = df[["time", "open", "high", "low", "close", "volume"]].dropna(subset=["time", "open", "high", "low", "close"])
    df = df.set_index("time")
    df.index = pd.to_datetime(df.index, utc=True)
    return df


def _fetch_ohlcv(symbol: str, start: str, end: str, freq: str) -> pd.DataFrame:
    """Fetch OHLCV data for backtesting.

    Priority:
    1. yfinance live download (requires internet + valid ticker)
    2. Local CSV files in data/ directory (always available for XAUUSD)

    The symbol is validated before use and any derived filesystem paths are
    confined to the data/ directory to prevent path traversal.
    """
    _sanitize_symbol(symbol)

    # 1. Try yfinance
    try:
        import yfinance as yf

        interval_map = {"1d": "1d", "1h": "1h", "15m": "15m", "5m": "5m"}
        interval = interval_map.get(freq, "1d")
        ticker = yf.Ticker(symbol)
        df = ticker.history(start=start, end=end, interval=interval)
        if not df.empty:
            df.columns = [c.lower() for c in df.columns]
            return df[["open", "high", "low", "close", "volume"]].dropna()
        logger.debug("yfinance returned empty for %s %s→%s", symbol, start, end)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.debug("yfinance failed (%s), trying local CSV: %s", symbol, exc)

    # 2. Local CSV fallback
    # Normalise the symbol to a safe stem: only alphanumeric + underscore.
    sym_upper = _re.sub(r"[^A-Za-z0-9]", "_", symbol.upper())
    if "_" not in sym_upper and len(sym_upper) == 6:
        sym_upper = sym_upper[:3] + "_" + sym_upper[3:]

    data_dir = pathlib.Path(__file__).parent.parent / "data"

    # The file stem must belong to THIS symbol. The map that used to sit here listed
    # XAUUSD's files for every symbol — `{"1d": ["XAU_USD_D", "XAUUSD_40Y", ...]}` — so a
    # EURUSD backtest was served gold bars under a EURUSD label. Nothing caught it: the
    # load failed on the date-column defect (see `_read_ohlcv_csv`), which turned a
    # silently wrong instrument into a plausible-looking "no data" refusal.
    #
    # sym_upper has already been sanitised to [A-Za-z0-9_] by _re.sub above;
    # _safe_csv_path applies a second allowlist check before any path is used.
    # `sym_upper` above is the SPLIT form (XAUUSD → XAU_USD), and the shipped files use
    # both spellings — XAUUSD_40Y.csv and XAU_USD_M.csv — so both are tried, compact first
    # because that is what the daily history is named.
    compact = sym_upper.replace("_", "")
    forms = [compact]
    if len(compact) == 6:
        forms.append(f"{compact[:3]}_{compact[3:]}")
    if sym_upper not in forms:
        forms.append(sym_upper)
    candidates: list[str] = []
    for form in forms:
        for hint in _FREQ_HINTS.get(freq, _FREQ_HINTS["1d"]):
            candidates.append(f"{form}{hint}")
    candidates += [f"{sym_upper}_H1", f"{sym_upper}_D", sym_upper]

    for stem in candidates:
        # _safe_csv_path enforces _STEM_RE (alphanumeric + underscore only,
        # no path separators) and a relative_to() containment check.
        # Returns None for any stem that would escape data_dir.
        csv_path = _safe_csv_path(data_dir, stem)
        if csv_path is None or not csv_path.exists():
            continue
        try:
            # Read the file, then find its own date column. The shipped CSVs do not
            # agree on what to call it — `data/XAUUSD_2Y.csv` says `date`, the 40Y/50Y
            # files say `Date` — and the loader used to demand `timestamp`, so every
            # one of them failed with "Missing column provided to 'parse_dates'" and
            # the endpoint answered 201 with zeroed metrics while its own error text
            # said "Available local data: XAUUSD (2005–present)". A refusal that names
            # data the loader then cannot read is worse than no message at all.
            #
            # csv_path is the output of _safe_csv_path which validates the stem
            # against an alphanumeric allowlist and confirms containment inside
            # data_dir via resolve()+relative_to().  No user-supplied string
            # reaches pd.read_csv directly.
            df = _read_ohlcv_csv(csv_path)

            # Filter to requested date range
            start_ts = pd.Timestamp(start, tz="UTC")
            end_ts = pd.Timestamp(end, tz="UTC")
            df = df[(df.index >= start_ts) & (df.index < end_ts)]

            if len(df) >= 10:
                logger.info(
                    "Backtest data: loaded %d bars from %s for %s %s→%s",
                    len(df),
                    csv_path.name,
                    symbol,
                    start,
                    end,
                )
                return df
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.debug("CSV load failed (%s): %s", csv_path, exc)

    # Say what is actually here, read from the directory rather than asserted from a
    # comment, so this message cannot name data the loader will then fail to read.
    available = sorted(p.stem for p in data_dir.glob("*.csv")) if data_dir.is_dir() else []
    raise BacktestDataUnavailable(
        f"No data for {symbol} {start}→{end} at {freq}. "
        f"Local CSVs present: {', '.join(available) if available else 'none'}. "
        "For another symbol attach a market-data feed, or add a CSV to data/ whose "
        "columns include a date column (timestamp/time/datetime/date) and open, high, "
        "low, close."
    )


async def _run_backtest(req: BacktestRequest) -> dict:
    """Run the backtest on the platform's canonical engine.

    Three defects lived in the ten lines this replaces, and each one hid the next:

    1. It drove `backtesting.engine.BacktestEngine` through its own duplicate data
       loader, which demanded a `timestamp` column while every shipped XAUUSD CSV says
       `date`/`Date` — so no local dataset could load and the endpoint's own message
       ("Available local data: XAUUSD (2005–present)") named data it could not read.
       `experiments/engine_config.HistoricalDataLoader` had read those files correctly
       all along; this module was the second implementation, and the wrong one.
    2. It built the strategy with `cls(**params)`, which no class in `strategies/`
       accepts (every one takes a `StrategyConfig`), so all fourteen advertised names
       raised `TypeError: __init__() missing 1 required positional argument: 'config'`.
       `strategies.registry.build()` is the constructor-aware builder.
    3. Even constructed, a `BaseStrategy` is not the callable that engine wants.
       `BacktestStrategyAdapter` is the translation layer, and `api/advanced_trading.py`
       already wires it — this is now the same wiring, so the two backtest surfaces
       cannot disagree about how a strategy is run.

    A run in which the strategy raised on every bar is refused, not returned as a flat
    curve (the rule `api/advanced_trading.py` states and this module now shares).
    """
    from backtesting.engine_config import BacktestConfig, BacktestEngine
    from backtesting.strategy_adapter import BacktestStrategyAdapter

    start_dt = datetime.fromisoformat(req.start_date)
    end_dt = datetime.fromisoformat(req.end_date)
    start_dt = start_dt if start_dt.tzinfo else start_dt.replace(tzinfo=UTC)
    end_dt = end_dt if end_dt.tzinfo else end_dt.replace(tzinfo=UTC)

    config = BacktestConfig(
        start_date=start_dt,
        end_date=end_dt,
        symbols=[req.symbol],
        initial_capital=req.initial_capital,
        timeframe=req.data_frequency,
        ticker=req.symbol,
    )
    engine = BacktestEngine(config=config)

    strategy = _load_strategy(
        req.strategy,
        req.strategy_params,
        symbol=req.symbol,
        timeframe=req.data_frequency,
    )
    adapter = BacktestStrategyAdapter(strategy, req.symbol)
    engine.add_strategy(adapter)

    try:
        result = await engine.run()
    except FileNotFoundError as exc:
        # The loader's own words: which symbol, which dates, which sources it tried.
        raise BacktestDataUnavailable(str(exc)) from exc

    errors = [*engine.strategy_errors, *adapter.errors]
    if errors and result.total_trades == 0:
        raise StrategyRaised(f"'{req.strategy}' raised on every bar and placed no trades. First error: {errors[0]}")

    final_equity = req.initial_capital * (1.0 + result.total_return)

    # Zero signals is not zero performance. Measured 2026-10-16: three shipped
    # strategies (MovingAverageCrossover, its8os, pullback) produced no signals
    # at all on 753 real XAUUSD daily bars while this endpoint answered
    # `status: completed` with 0 trades / 0.00% — a flat curve that reads as a
    # result. When nothing ever acted, say so on the response instead of letting
    # the zeros speak for the strategy.
    signals = sum(int(getattr(strategy, "signals_emitted", 0)) for strategy in engine.strategies)
    notice: str | None = None
    if result.total_trades == 0 and signals == 0:
        notice = (
            f"no_signals: '{req.strategy}' produced 0 signals over {req.start_date}…{req.end_date} "
            "for this symbol — the flat 0.00% is the absence of decisions, not the strategy's "
            "performance. Widen the window, change strategy parameters, or pick another strategy."
        )
        logger.warning("Backtest completed with no signals: %s %s", req.strategy, req.symbol)

    raw = dict(result.metrics or {})
    raw.update(
        {
            "winning_trades": result.winning_trades,
            "losing_trades": result.losing_trades,
            "profit_factor": result.profit_factor,
            "sharpe_se": result.sharpe_se,
            "strategy_errors": errors[:5],
            "bars": len(result.equity_curve or []),
        }
    )
    return {
        "final_equity": round(final_equity, 2),
        "total_return_pct": round(result.total_return * 100, 4),
        "max_drawdown_pct": round(result.max_drawdown * 100, 4),
        "sharpe_ratio": round(result.sharpe_ratio, 4),
        "total_trades": result.total_trades,
        "win_rate_pct": round(result.win_rate * 100, 2),
        "signals": signals,
        "notice": notice,
        "raw": raw,
    }


def _run_backtest_sync(req: BacktestRequest) -> dict:
    """Synchronous entry point, for the walk-forward path (which is not async).

    Same shape as `refresh_leaderboard_cache` in `api/social_feed.py`: run the coroutine
    directly when no loop is running, and on a worker thread's own loop when one is —
    never `asyncio.run` inside a running loop, which raises instead of running.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_run_backtest(req))
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _run_backtest(req)).result()


# ── Endpoints ─────────────────────────────────────────────────────────────────


def _run_real_backtest(
    strategy_name: str,
    symbol: str,
    days: int,
    initial_capital: float,
) -> dict:
    """Run a real backtest for the given strategy/symbol over a date range of `days` days."""
    from datetime import timedelta

    end_dt = datetime.now(UTC)
    start_dt = end_dt - timedelta(days=days)
    req = BacktestRequest(
        strategy=strategy_name,
        symbol=symbol,
        start_date=start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        end_date=end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        initial_capital=initial_capital,
    )
    return _run_backtest_sync(req)


@router.get("/strategies")
async def list_strategies(_user: TokenPayload = Depends(get_current_user)):
    """List the strategies this deployment can actually build.

    The list is filtered by the registry that builds them, so it cannot advertise a name
    that `POST /run` would then fail to construct — which is what it did for all fourteen
    names before 2026-10-14. Canonical registry names are included as well as the aliases
    this map has always carried.
    """
    from strategies.registry import available_strategies, normalise

    built = set(available_strategies())
    advertised = [n for n in _STRATEGY_MAP if normalise(n) in built]
    return {"strategies": sorted({*advertised, *built})}


@router.post("/run", response_model=BacktestResult, status_code=status.HTTP_201_CREATED)
async def run_backtest(
    req: BacktestRequest,
    _user: TokenPayload = Depends(require_plan("professional")),
):
    """
    Run a backtest for the given strategy and symbol.

    Loads the symbol's own history — the repository's CSV files under ``data/`` or the
    database — through the canonical engine (``backtesting.engine_config.BacktestEngine``)
    with the strategy built by ``strategies.registry.build``, and returns the engine's
    metrics. This docstring used to say "Fetches OHLCV data from Yahoo Finance", which was
    never true of the code below it: an offline deployment has no Yahoo feed, so the run
    fell back to whatever local file matched a symbol-independent list (F-138).

    A run that cannot produce metrics **refuses** — 422 with the reason and a remedy, or
    500 when the engine itself raises — and persists nothing. It never answers ``201`` with
    zeros standing in for a result.
    """
    # Sanitize user-supplied symbol at the handler boundary so CodeQL can
    # verify no tainted value reaches filesystem path construction.
    _sanitize_symbol(req.symbol)

    run_id = str(uuid.uuid4())
    created_at = datetime.now(UTC).isoformat()

    try:
        metrics = await _run_backtest(req)
        # _run_backtest_sync returns a 'raw' key with the full PerformanceMetrics
        # dict for internal use.  Strip it before building BacktestResult so
        # Pydantic doesn't raise a validation error on the unknown field.
        metrics_for_model = {k: v for k, v in metrics.items() if k != "raw"}
        result = {
            "run_id": run_id,
            "strategy": req.strategy,
            "symbol": req.symbol,
            "start_date": req.start_date,
            "end_date": req.end_date,
            "initial_capital": req.initial_capital,
            "status": "completed",
            "error": None,
            "created_at": created_at,
            **metrics_for_model,
        }
    except BacktestDataUnavailable as exc:
        # A backtest that could not be run is not a backtest that returned zero.
        # This used to answer `201 Created` with `final_equity = initial_capital`,
        # `sharpe_ratio = 0.0`, `win_rate_pct = 0.0` and `status: "error"` — every
        # number fabricated from the request, served under the same status as a real
        # result, and persisted, so a caller reading only the metrics saw a flat,
        # zero-drawdown "result". The refusal now carries what is missing and what
        # would fix it, and nothing is persisted: no run happened.
        logger.warning("Backtest refused: %s", exc)
        raise HTTPException(
            status_code=422,
            detail={
                "error": "backtest_data_unavailable",
                "message": str(exc),
                "symbol": req.symbol,
                "start_date": req.start_date,
                "end_date": req.end_date,
                "data_frequency": req.data_frequency,
                "remedy": [
                    "Run XAUUSD over a range the local daily CSV covers (data/XAUUSD_40Y.csv begins 2000-08-30).",
                    "Or attach a market-data feed so the requested symbol has bars.",
                ],
            },
        ) from exc
    except StrategyRaised as exc:
        # The strategy exists and was built, then raised on every bar. The caller is
        # told which strategy and what the first error was, instead of being handed a
        # flat 0.00% "result".
        logger.warning("Backtest strategy raised: %s", exc)
        raise HTTPException(
            status_code=422,
            detail={
                "error": "strategy_raised",
                "message": str(exc),
                "strategy": req.strategy,
                "symbol": req.symbol,
                "remedy": [
                    "Try another strategy from GET /api/backtesting/strategies.",
                    "Or widen the date range: a strategy that raises on every bar of a "
                    "short range is usually short of history.",
                ],
            },
        ) from exc
    except ValueError as exc:
        # The request names a strategy or parameter that does not exist — a client
        # error, not a server fault, and not a zero-filled result either.
        logger.warning("Backtest request rejected: %s", exc)
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_backtest_request",
                "message": str(exc),
                "strategy": req.strategy,
                "symbol": req.symbol,
            },
        ) from exc
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("Backtest failed: %s", exc)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "backtest_failed",
                "message": "The backtest engine raised; the traceback is in the server log.",
            },
        ) from exc

    _persist_result(run_id, result, user_id=_user.sub)
    return BacktestResult(**result)


@router.get("/walk-forward", summary="List all walk-forward results")
async def list_walk_forward_results(
    _user: TokenPayload = Depends(get_current_user),
    limit: int = 20,
):
    """Return the caller's walk-forward results, newest first."""
    _load_wf_results_from_db()
    mine = [r for r in _wf_results.values() if _visible_run(r, _user.sub)]
    items = sorted(mine, key=lambda r: r.get("created_at", ""), reverse=True)
    return {"results": items[:limit], "total": len(items)}


@router.get("/walk-forward/latest")
async def get_latest_walk_forward(_user: TokenPayload = Depends(get_current_user)):
    """Return the most recent walk-forward result.

    Returns 404 when no walk-forward run has been executed yet.
    Trigger a run via POST /api/backtest/walk-forward/run first.
    """
    _load_wf_results_from_db()
    mine = [r for r in _wf_results.values() if _visible_run(r, _user.sub)]
    if mine:
        latest = sorted(
            mine,
            key=lambda r: r.get("created_at", ""),
            reverse=True,
        )[0]
        return latest
    raise HTTPException(
        status_code=404,
        detail="No walk-forward results found. Run a walk-forward backtest first.",
    )


@router.get("/walk-forward/{run_id}")
async def get_walk_forward(run_id: str, _user: TokenPayload = Depends(get_current_user)):
    """Return one of the caller's walk-forward results."""
    _load_wf_results_from_db()
    return _owned_run(_wf_results, run_id, _user.sub, kind="Walk-forward result")


class WalkForwardRequest(BaseModel):
    strategy: str = Field(..., description="Strategy name to walk-forward test")
    symbol: str = Field(..., min_length=1, max_length=20)
    initial_capital: float = Field(10000.0, gt=0)
    # `_walk_forward_execute` loads the strategy with `timeframe=req.data_frequency`
    # (9dfaec12) — without this field every walk-forward run died with an
    # AttributeError. Same vocabulary as BacktestRangeRequest above.
    data_frequency: str = Field("1d", description="'1d', '1h', '15m'")
    n_splits: int = Field(5, ge=2, le=20, description="Number of train/test folds")
    train_ratio: float = Field(0.7, gt=0.0, lt=1.0, description="Fraction of each fold used for training")
    purge_days: int = Field(
        5,
        ge=0,
        le=90,
        description=(
            "Embargo between a fold's training and test periods. The bar immediately "
            "after the training cut still carries the state that produced the last "
            "training signal, so scoring on it leaks. Matches the purge in "
            "backtesting/walk_forward.py::WalkForwardEngine."
        ),
    )
    strategy_params: dict[str, Any] | None = None


def _run_backtest_window(
    strategy_name: str,
    symbol: str,
    start: datetime,
    end: datetime,
    initial_capital: float,
) -> dict:
    """Backtest a strategy over an EXPLICIT window.

    `_run_real_backtest` takes a count of days and always ends at
    `datetime.now(UTC)`. That is fine for a single "last N days" run and was
    catastrophic for walk-forward, which needs each fold measured over its own
    period — see `_walk_forward_execute` below (F123).
    """
    req = BacktestRequest(
        strategy=strategy_name,
        symbol=symbol,
        start_date=start.strftime("%Y-%m-%dT%H:%M:%S"),
        end_date=end.strftime("%Y-%m-%dT%H:%M:%S"),
        initial_capital=initial_capital,
    )
    return _run_backtest_sync(req)


def _walk_forward_execute(req: WalkForwardRequest, run_id: str, user_id: str) -> None:
    """Run the folds and persist the result.

    Module level rather than a closure so it can be driven directly by a test.
    The defect below could not be caught while the only way in was an HTTP
    request that started a background task.

    **What this used to do.** It computed each fold's train and test windows,
    then called `_run_real_backtest(strategy, symbol, days, capital)` with only
    the *length* of each. That helper always ends at `datetime.now(UTC)`, so
    every fold measured the same recent period — train the last
    `fold_days * train_ratio` days, test the last `fold_days * (1 - train_ratio)`
    days — with the test window contained entirely inside the training window,
    and the computed fold dates reaching the response as labels for a
    computation that never happened. Five folds, one window, total leakage, and
    an `avg_test_sharpe` that was the recent period's Sharpe averaged with
    itself.

    **What it does now.** Each fold is measured over its own window, the folds
    advance through time, and an embargo separates training from testing —
    `WalkForwardEngine` purges for the same reason: the bar immediately after
    the training cut still carries the state that produced the last training
    signal.

    `backtesting/walk_forward.py::WalkForwardEngine` is not called from here,
    deliberately. It is a parameter-grid optimiser — `run(data,
    strategy_factory, parameter_grid)` — and this endpoint validates one
    parameterisation against out-of-sample data. Reaching for it would mean
    inventing a grid the caller did not ask for. Its purge semantics are what
    was worth borrowing, and they are.
    """
    created_at = datetime.now(UTC).isoformat()
    pending: dict[str, Any] = {
        "run_id": run_id,
        "strategy": req.strategy,
        "symbol": req.symbol,
        "n_splits": req.n_splits,
        "train_ratio": req.train_ratio,
        "purge_days": req.purge_days,
        "status": "running",
        "created_at": created_at,
        "folds": [],
    }

    try:
        _load_strategy(req.strategy, req.strategy_params, symbol=req.symbol, timeframe=req.data_frequency)
    except ValueError as exc:
        _persist_wf_result(run_id, {**pending, "status": "error", "error": str(exc)}, user_id=user_id)
        return

    from datetime import timedelta

    total_days = 365 * 3
    end_dt = datetime.now(UTC)
    start_dt = end_dt - timedelta(days=total_days)
    fold_days = total_days // req.n_splits
    folds: list[dict] = []

    for i in range(req.n_splits):
        fold_start = start_dt + timedelta(days=i * fold_days)
        fold_end = fold_start + timedelta(days=fold_days)
        train_end = fold_start + timedelta(days=int(fold_days * req.train_ratio))
        # The embargo sits between them and belongs to neither.
        test_start = train_end + timedelta(days=req.purge_days)

        if test_start >= fold_end:
            folds.append(
                {
                    "fold": i + 1,
                    "error": (
                        f"purge_days={req.purge_days} leaves no test period in a "
                        f"{fold_days}-day fold at train_ratio={req.train_ratio}"
                    ),
                }
            )
            continue

        try:
            train_result = _run_backtest_window(req.strategy, req.symbol, fold_start, train_end, req.initial_capital)
            test_result = _run_backtest_window(req.strategy, req.symbol, test_start, fold_end, req.initial_capital)
            folds.append(
                {
                    "fold": i + 1,
                    "train_start": fold_start.date().isoformat(),
                    "train_end": train_end.date().isoformat(),
                    "test_start": test_start.date().isoformat(),
                    "test_end": fold_end.date().isoformat(),
                    "purge_days": req.purge_days,
                    "train_sharpe": train_result.get("sharpe_ratio", 0.0),
                    "test_sharpe": test_result.get("sharpe_ratio", 0.0),
                    "train_return_pct": train_result.get("total_return_pct", 0.0),
                    "test_return_pct": test_result.get("total_return_pct", 0.0),
                    "train_max_dd": train_result.get("max_drawdown_pct", 0.0),
                    "test_max_dd": test_result.get("max_drawdown_pct", 0.0),
                }
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.warning("Walk-forward fold %d failed: %s", i + 1, exc)
            folds.append({"fold": i + 1, "error": str(exc)})

    valid = [f for f in folds if "error" not in f]
    avg_test_sharpe = sum(f["test_sharpe"] for f in valid) / len(valid) if valid else 0.0
    avg_test_return = sum(f["test_return_pct"] for f in valid) / len(valid) if valid else 0.0

    _persist_wf_result(
        run_id,
        {
            **pending,
            "status": "completed",
            "folds": folds,
            "summary": {
                "avg_test_sharpe": round(avg_test_sharpe, 3),
                "avg_test_return_pct": round(avg_test_return, 2),
                "folds_completed": len(valid),
                "folds_failed": req.n_splits - len(valid),
            },
            "completed_at": datetime.now(UTC).isoformat(),
        },
        user_id=user_id,
    )


@router.post("/walk-forward/run", status_code=status.HTTP_202_ACCEPTED)
async def run_walk_forward(
    req: WalkForwardRequest,
    background_tasks: BackgroundTasks,
    _user: TokenPayload = Depends(require_plan("professional")),
):
    """Trigger a walk-forward backtest. Returns run_id immediately; poll GET /walk-forward/{run_id}."""
    run_id = str(uuid.uuid4())

    # Seed a pending record so the frontend can poll immediately.
    _persist_wf_result(
        run_id,
        {
            "run_id": run_id,
            "strategy": req.strategy,
            "symbol": req.symbol,
            "n_splits": req.n_splits,
            "train_ratio": req.train_ratio,
            "purge_days": req.purge_days,
            "status": "running",
            "created_at": datetime.now(UTC).isoformat(),
            "folds": [],
        },
        user_id=_user.sub,
    )

    background_tasks.add_task(_walk_forward_execute, req, run_id, _user.sub)
    return {"run_id": run_id, "status": "running"}


@router.get("/results", response_model=list[BacktestResult])
async def list_results(
    _user: TokenPayload = Depends(get_current_user),
    limit: int = 20,
):
    """Return the caller's most recent backtest results, newest first.

    This returned every user's runs: a result carries the strategy, symbol,
    date range, return, Sharpe, drawdown and win rate — one user's research.
    """
    _load_results_from_db()
    mine = [r for r in _results.values() if _visible_run(r, _user.sub)]
    items = sorted(mine, key=lambda r: r["created_at"], reverse=True)
    return [BacktestResult(**r) for r in items[:limit]]


@router.get("/list", response_model=list[BacktestResult])
async def list_results_alias(
    _user: TokenPayload = Depends(get_current_user),
    limit: int = 20,
):
    """Alias for GET /results — used by the frontend backtesting list view."""
    return await list_results(_user=_user, limit=limit)


@router.get("/results/{run_id}", response_model=BacktestResult)
async def get_result(
    run_id: str,
    _user: TokenPayload = Depends(get_current_user),
):
    """Get one of the caller's backtest results by run_id."""
    _load_results_from_db()
    if run_id not in _results:
        # Try a direct DB lookup in case the cache was cold
        value = db_get(f"{_DB_PREFIX}{run_id}")
        if value:
            _results[run_id] = value
        else:
            raise HTTPException(status_code=404, detail="Result not found")
    return BacktestResult(**_owned_run(_results, run_id, _user.sub))


@router.get(
    "/{run_id}/report.pdf",
    summary="Download backtest report as PDF",
    response_class=StreamingResponse,
)
async def download_pdf_report(
    run_id: str,
    _user: TokenPayload = Depends(get_current_user),
):
    """
    Generate and stream a PDF report for a completed backtest.

    The report includes: strategy metadata, performance summary table,
    key metrics (Sharpe, drawdown, win rate), and a disclaimer.
    """
    if run_id not in _results:
        # Try DB lookup on cold cache (e.g. after process restart)
        value = db_get(f"{_DB_PREFIX}{run_id}")
        if value:
            _results[run_id] = value
        else:
            raise HTTPException(status_code=404, detail="Backtest result not found")

    result = _owned_run(_results, run_id, _user.sub, kind="Backtest result")
    pdf_bytes = _build_pdf(result)

    filename = f"backtest_{result['strategy']}_{result['symbol']}_{run_id[:8]}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── PDF builder ───────────────────────────────────────────────────────────────


# ── Multi-symbol backtest endpoints ──────────────────────────────────────────


class MultiSymbolBacktestRequest(BaseModel):
    years: int = Field(10, ge=1, le=50, description="Years of history to fetch")
    oos_frac: float = Field(0.3, ge=0.1, le=0.5, description="OOS fraction")
    target_n: int = Field(600, ge=100, description="Minimum N trades for Sharpe gate")
    extended: bool = Field(
        False,
        description=(
            "Use 7-symbol set (XAU+BTC+ETH+EUR/USD+GBP/USD+Silver+Oil) "
            "targeting N>919 for SE≤0.10. Default uses 3-symbol set. "
            "Ignored when `symbols` is given — an explicit universe wins."
        ),
    )
    symbols: list[str] | None = Field(
        None,
        max_length=32,
        description=(
            "Explicit HOPEFX universe symbols to backtest (e.g. ['XAUUSD', "
            "'EURUSD', 'BTCUSD']). Every symbol the platform trades is valid "
            "(GET /api/trading/symbols). Omit for the default 3-symbol set. "
            "Symbols without fetchable history are reported per-symbol in the "
            "response — never silently substituted."
        ),
    )
    smoke: bool = Field(False, description="Fast smoke run (3 years, for CI/testing)")


class MultiSymbolBacktestResponse(BaseModel):
    run_id: str
    status: str
    run_at: str
    years: int
    oos_frac: float
    extended: bool
    n_symbols: int
    pooled_n_trades: int
    pooled_sharpe: float
    # Unmeasured is None, never 0.0: a report with no trades has no Sharpe SE, and
    # `inf` cannot be served at all (F-47 follow-on, found live 2026-10-14).
    pooled_sharpe_se: float | None
    sharpe_gate_passed: bool
    sharpe_credible: bool
    message: str
    report_path: str
    # Per-symbol truthfulness (owner directive: backtest ALL available
    # symbols — and say exactly which ones had bars and which did not).
    symbols_requested: list[str] = Field(default_factory=list)
    symbols_ok: list[str] = Field(default_factory=list)
    symbols_failed: list[str] = Field(default_factory=list)
    # Long-history provenance (owner directive 2026-10-16): which symbols ran on
    # measured bars, which ran on a labelled model, and whether this run may be read
    # as evidence. A run containing any modelled series is not evidence about those
    # markets — the flag is False and `history_caveat` names them.
    history_measured_symbols: list[str] = Field(default_factory=list)
    history_modelled_symbols: list[str] = Field(default_factory=list)
    history_evidence_eligible: bool = False
    history_caveat: str | None = None


@router.post(
    "/multi-symbol",
    response_model=MultiSymbolBacktestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run multi-symbol backtest",
)
async def run_multi_symbol_backtest(
    req: MultiSymbolBacktestRequest,
    _user: TokenPayload = Depends(require_plan("professional")),
):
    """
    Run the multi-symbol backtest engine and return pooled results.

    Delegates to `backtest/multi_symbol_backtest.py`. Runs synchronously in a
    thread-pool executor so the event loop is not blocked.

    - Default (extended=false): XAU/USD + BTC/USD + ETH/USD, target N≥600
    - Extended (extended=true): 7 symbols, target N>919, SE≤0.10 gate
    - Explicit universe (symbols=[...]): any symbols the platform trades
      (GET /api/trading/symbols) — owner directive 2026-10-15: "Backtest must
      backtest ALL available symbols." Unknown names 400 with the valid
      universe; symbols whose history cannot be fetched are reported in
      `symbols_failed`, never silently substituted.
    - Smoke (smoke=true): 3-year fast run for CI/testing

    Results are saved to `backtest/results/multi_symbol_report[_extended].json`.
    """
    import asyncio
    import functools

    try:
        from backtesting.multi_symbol_backtest import UNIVERSE_TICKERS
        from backtesting.multi_symbol_backtest import run_backtest as _run_backtest
    except ImportError as exc:
        logger.error("multi_symbol_backtest module unavailable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="multi_symbol_backtest module unavailable — check server logs",
        ) from None

    # Explicit universe → (ticker, display, pip) tuples for the engine.
    # Validated against the trading catalogue HERE so a typo is a fast 400,
    # not a failure twenty minutes into a long run.
    sym_tuples: list[tuple[str, str, float]] | None = None
    requested: list[str] = []
    if req.symbols is not None:
        from api.trading import _SYMBOL_CATALOGUE

        unknown: list[str] = []
        seen: set[str] = set()
        for raw in req.symbols:
            sym = str(raw).strip().upper().replace("/", "").replace("-", "")
            if not sym:
                continue
            if sym not in _SYMBOL_CATALOGUE or sym not in UNIVERSE_TICKERS:
                unknown.append(str(raw))
                continue
            if sym not in seen:
                seen.add(sym)
                requested.append(sym)
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unknown symbol(s): {', '.join(unknown)}. The backtestable "
                    f"universe is: {', '.join(sorted(_SYMBOL_CATALOGUE))} "
                    "(live copy: GET /api/trading/symbols)."
                ),
            )
        if not requested:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="`symbols` contained no usable symbol — send at least one "
                "from the trading universe, or omit the field for the default set.",
            )
        sym_tuples = [(UNIVERSE_TICKERS[s], s, float(_SYMBOL_CATALOGUE[s].get("pip_size", 0.01))) for s in requested]

    loop = asyncio.get_running_loop()
    try:
        report = await loop.run_in_executor(
            None,
            functools.partial(
                _run_backtest,
                years=req.years,
                oos_frac=req.oos_frac,
                target_n=req.target_n,
                smoke=req.smoke,
                symbols=sym_tuples,
                extended=req.extended,
            ),
        )
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception("Multi-symbol backtest failed")
        raise HTTPException(status_code=500, detail="Backtest failed — check server logs") from None

    pooled = report.get("pooled", {})
    report_filename = "multi_symbol_report_extended.json" if req.extended else "multi_symbol_report.json"

    # Per-symbol truth: which symbols produced trades and which could not be
    # fetched/backtested. The engine records an "error" key per failed symbol.
    per_symbol = [r for r in (report.get("symbols") or []) if isinstance(r, dict)]
    symbols_ok = [str(r.get("symbol")) for r in per_symbol if "error" not in r]
    symbols_failed = [str(r.get("symbol")) for r in per_symbol if "error" in r]

    history = report.get("history") or {}
    return MultiSymbolBacktestResponse(
        run_id=str(uuid.uuid4()),
        status="completed",
        run_at=report.get("run_at", datetime.now(UTC).isoformat()),
        years=report.get("years", req.years),
        oos_frac=report.get("oos_frac", req.oos_frac),
        extended=report.get("extended", req.extended),
        n_symbols=report.get("n_symbols", len(per_symbol)),
        pooled_n_trades=pooled.get("n_total_trades", 0),
        pooled_sharpe=pooled.get("pooled_sharpe", 0.0),
        pooled_sharpe_se=pooled.get("pooled_sharpe_se"),
        sharpe_gate_passed=pooled.get("sharpe_gate_passed", False),
        sharpe_credible=pooled.get("sharpe_credible", False),
        message=pooled.get("message", ""),
        report_path=f"backtest/results/{report_filename}",
        symbols_requested=requested or [str(r.get("symbol")) for r in per_symbol],
        symbols_ok=symbols_ok,
        symbols_failed=symbols_failed,
        history_measured_symbols=history.get("measured_symbols", []),
        history_modelled_symbols=history.get("modelled_symbols", []),
        history_evidence_eligible=bool(history.get("evidence_eligible", False)),
        history_caveat=history.get("caveat"),
    )


@router.get(
    "/multi-symbol/latest",
    summary="Latest multi-symbol backtest report",
)
async def get_latest_multi_symbol_report(
    extended: bool = False,
    _user: TokenPayload = Depends(require_plan("professional")),
):
    """
    Return the most recent saved multi-symbol backtest report.

    Pass `extended=true` to read the 7-symbol extended report.
    Returns 404 if no report has been run yet.
    """
    import json
    from pathlib import Path

    filename = "multi_symbol_report_extended.json" if extended else "multi_symbol_report.json"
    report_path = Path("backtest/results") / filename

    if not report_path.exists():
        raise HTTPException(
            status_code=404,
            detail=(
                f"No {'extended ' if extended else ''}multi-symbol report found. "
                f"Run POST /api/backtest/multi-symbol{'?extended=true' if extended else ''} first."
            ),
        )

    try:
        report = json.loads(await asyncio.to_thread(report_path.read_text, encoding="utf-8"))
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Could not read report: %s", exc)
        raise HTTPException(status_code=500, detail="Could not read report — check server logs") from None

    # Sanitise non-finite floats (NaN/±Inf) that are invalid in strict JSON.
    # These can appear in pooled statistics when there are zero trades.
    import math
    from fastapi.responses import JSONResponse as _JSONResponse

    def _sanitise(obj):
        if isinstance(obj, float) and not math.isfinite(obj):
            return None
        if isinstance(obj, dict):
            return {k: _sanitise(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_sanitise(v) for v in obj]
        return obj

    return _JSONResponse(content=_sanitise(report))


@router.get(
    "/reconciled/investigation",
    summary="Reconciled backtest root cause investigation results",
)
async def get_reconciled_investigation(
    _user: TokenPayload = Depends(require_plan("professional")),
):
    """
    Return the root cause investigation for the -4.18 Sharpe reconciled backtest.

    Runs four sweeps on the existing trade log:
    1. Confidence threshold sweep (0.55 → 0.75)
    2. Hold period sweep (1-bar → 10-bar)
    3. Accuracy vs P&L correlation (direction-P&L match rate)
    4. Cost sensitivity ($0 → $140 round-trip)

    Results are cached in data/backtest_investigation.json.
    Pass ?refresh=true to re-run the investigation.
    """
    import json
    from pathlib import Path

    cache_path = Path("data/backtest_investigation.json")
    if cache_path.exists():
        try:
            return json.loads(await asyncio.to_thread(cache_path.read_text, encoding="utf-8"))
        except Exception as _exc:  # pylint: disable=broad-exception-caught
            logger.debug("Suppressed exception: %s", _exc)

    # Run investigation synchronously (fast — no model inference needed)
    try:
        import sys

        sys.path.insert(0, str(Path(__file__).parent.parent))
        from backtesting.reconciled_backtest_investigation import run_investigation

        results = run_investigation(smoke=False)
        await asyncio.to_thread(cache_path.write_text, json.dumps(results, indent=2), encoding="utf-8")
        return results
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Investigation failed: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Investigation failed — ensure data/reconciled_backtest.json exists and check server logs",
        ) from None


@router.post(
    "/reconciled/investigation/refresh",
    summary="Re-run reconciled backtest root cause investigation",
)
async def refresh_reconciled_investigation(
    background_tasks: BackgroundTasks,
    _user: TokenPayload = Depends(require_plan("professional")),
):
    """
    Trigger a fresh root cause investigation run in the background.

    Overwrites data/backtest_investigation.json with updated results.
    Poll GET /api/backtest/reconciled/investigation to retrieve results.
    """

    def _run():
        try:
            import json as _json
            import sys
            from pathlib import Path as _Path

            sys.path.insert(0, str(_Path(__file__).parent.parent))
            from backtesting.reconciled_backtest_investigation import run_investigation

            results = run_investigation(smoke=False)
            _Path("data/backtest_investigation.json").write_text(_json.dumps(results, indent=2), encoding="utf-8")
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("Investigation refresh failed: %s", exc)

    background_tasks.add_task(_run)
    return {
        "status": "queued",
        "message": "Investigation running in background. Poll GET /api/backtest/reconciled/investigation for results.",
    }


# ── Replay-backed backtest endpoints ─────────────────────────────────────────


class ReplayBacktestRequest(BaseModel):
    start_date: str = Field(..., json_schema_extra={"example": "2022-01-01"})
    end_date: str = Field(..., json_schema_extra={"example": "2022-12-31"})
    symbol: str = Field("XAU_USD", json_schema_extra={"example": "XAU_USD"})
    initial_capital: float = Field(10_000.0, gt=0)
    strategy: str = Field(
        "microstructure_heuristic",
        description="Strategy name registered in strategy registry",
    )


class RegimeStressRequest(BaseModel):
    strategy: str = Field("microstructure_heuristic")
    initial_capital: float = Field(10_000.0, gt=0)
    regimes: list[str] | None = Field(
        None,
        description="Subset of regime names to run. Omit for all built-in regimes.",
    )


@router.post("/replay/run", summary="Run tick-level backtest via Dukascopy replay")
async def run_replay_backtest(
    req: ReplayBacktestRequest,
    background_tasks: BackgroundTasks,
    _user: TokenPayload = Depends(require_plan("professional")),
) -> dict[str, Any]:
    """
    Run a tick-level backtest using real Dukascopy historical data.

    Data flows: Dukascopy bi5 → MarketReplayEngine → DQE → BacktestEngine.
    Causal ordering is enforced — no look-ahead bias.

    Returns immediately with run_id. Poll /api/backtesting/results/{run_id}.
    """
    run_id = str(uuid.uuid4())[:12]

    async def _run():
        try:
            from backtesting.replay_connector import ReplayBacktestRunner

            start = datetime.fromisoformat(req.start_date).replace(tzinfo=UTC)
            end = datetime.fromisoformat(req.end_date).replace(tzinfo=UTC)

            # Build a minimal strategy function from the strategy name
            strategy_fn = _resolve_strategy(req.strategy)

            runner = ReplayBacktestRunner(
                strategy_fn=strategy_fn,
                symbols=[req.symbol],
                initial_capital=req.initial_capital,
            )
            metrics = await runner.run(start=start, end=end, symbol=req.symbol)

            _persist_result(
                run_id,
                {
                    "run_id": run_id,
                    "type": "replay",
                    "strategy": req.strategy,
                    "symbol": req.symbol,
                    "start_date": req.start_date,
                    "end_date": req.end_date,
                    "initial_capital": req.initial_capital,
                    "status": "completed",
                    "metrics": {
                        "total_return": getattr(metrics, "total_return", None),
                        "sharpe_ratio": getattr(metrics, "sharpe_ratio", None),
                        "max_drawdown": getattr(metrics, "max_drawdown", None),
                        "win_rate": getattr(metrics, "win_rate", None),
                        "total_trades": getattr(metrics, "total_trades", None),
                        "profit_factor": getattr(metrics, "profit_factor", None),
                    }
                    if metrics
                    else {},
                    "completed_at": datetime.now(UTC).isoformat(),
                },
                user_id=_user.sub,
            )
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("Replay backtest %s failed", run_id)
            _persist_result(
                run_id,
                {"run_id": run_id, "status": "error", "error": "Task failed — check server logs"},
                user_id=_user.sub,
            )

    _persist_result(run_id, {"run_id": run_id, "status": "running"}, user_id=_user.sub)
    background_tasks.add_task(_run)
    return {
        "run_id": run_id,
        "status": "running",
        "message": f"Poll /api/backtesting/results/{run_id} for completion",
    }


@router.post("/replay/stress", summary="Regime-shift stress test across historical regimes")
async def run_regime_stress_test(
    req: RegimeStressRequest,
    background_tasks: BackgroundTasks,
    _user: TokenPayload = Depends(require_plan("professional")),
) -> dict[str, Any]:
    """
    Run the strategy across all built-in stress regimes using real tick data.

    Regimes: covid_crash_2020, gold_flash_crash_2021, fed_rate_shock_2022,
             ukraine_war_spike_2022, svb_banking_crisis_2023, normal_baseline_2019

    Returns immediately with run_id. Poll /api/backtesting/results/{run_id}.
    """
    run_id = str(uuid.uuid4())[:12]

    async def _run():
        try:
            from backtesting.replay_connector import (
                STRESS_REGIMES,
                RegimeShiftStressTester,
            )

            strategy_fn = _resolve_strategy(req.strategy)

            # Filter regimes if requested
            regimes = None
            if req.regimes:
                regimes = [r for r in STRESS_REGIMES if r.name in req.regimes]

            tester = RegimeShiftStressTester(
                strategy_fn=strategy_fn,
                strategy_name=req.strategy,
                initial_capital=req.initial_capital,
                regimes=regimes,
            )
            report = await tester.run_all_regimes()

            _persist_result(
                run_id,
                {
                    "run_id": run_id,
                    "type": "regime_stress",
                    "strategy": req.strategy,
                    "status": "completed",
                    "regimes_run": report.regimes_run,
                    "regimes_passed": report.regimes_passed,
                    "regimes_failed": report.regimes_failed,
                    "worst_drawdown": report.worst_drawdown(),
                    "best_sharpe": report.best_sharpe(),
                    "worst_sharpe": report.worst_sharpe(),
                    "summary": tester.summary(report),
                    "results": [
                        {
                            "regime": r.regime.name,
                            "description": r.regime.description,
                            "passed": r.passed,
                            "tick_count": r.tick_count,
                            "error": r.error,
                            "metrics": {
                                "total_return": getattr(r.metrics, "total_return", None),
                                "sharpe_ratio": getattr(r.metrics, "sharpe_ratio", None),
                                "max_drawdown": getattr(r.metrics, "max_drawdown", None),
                                "win_rate": getattr(r.metrics, "win_rate", None),
                                "total_trades": getattr(r.metrics, "total_trades", None),
                            }
                            if r.metrics
                            else None,
                        }
                        for r in report.results
                    ],
                    "completed_at": datetime.now(UTC).isoformat(),
                },
                user_id=_user.sub,
            )
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("Regime stress %s failed", run_id)
            _persist_result(
                run_id,
                {"run_id": run_id, "status": "error", "error": "Task failed — check server logs"},
                user_id=_user.sub,
            )

    _persist_result(run_id, {"run_id": run_id, "status": "running"}, user_id=_user.sub)
    background_tasks.add_task(_run)
    return {
        "run_id": run_id,
        "status": "running",
        "message": f"Poll /api/backtesting/results/{run_id} for completion",
    }


@router.get("/replay/regimes", summary="List available stress regimes")
async def list_stress_regimes() -> list[dict[str, Any]]:
    """Return all built-in stress regime definitions."""
    from backtesting.replay_connector import STRESS_REGIMES

    return [
        {
            "name": r.name,
            "start": r.start.isoformat(),
            "end": r.end.isoformat(),
            "description": r.description,
            "expected_vol_mult": r.expected_vol_mult,
        }
        for r in STRESS_REGIMES
    ]


def _resolve_strategy(strategy_name: str) -> Any:
    """
    Resolve a strategy name to a callable for BacktestEngine.

    Falls back to a microstructure heuristic if the named strategy
    is not found in the registry.
    """

    def _microstructure_heuristic(timestamp, symbol, tick, positions, capital, history):
        """Minimal OFI-based strategy for testing the replay pipeline."""
        from backtesting.engine import Order, OrderSide, OrderType
        # uuid is already imported at module level; alias to avoid shadowing

        if symbol in positions:
            return []

        # Simple momentum: buy if ask > recent average
        if len(history) < 20:
            return []

        recent_mids = [h.get("equity", capital) for h in history[-20:]]
        avg = sum(recent_mids) / len(recent_mids)
        current_mid = (tick.bid + tick.ask) / 2

        if current_mid > avg * 1.001:
            return [
                Order(
                    order_id=str(uuid.uuid4()),
                    timestamp=timestamp,
                    symbol=symbol,
                    side=OrderSide.BUY,
                    order_type=OrderType.MARKET,
                    quantity=0.01,
                )
            ]
        return []

    # Strategy registry lookup
    _registry = {
        "microstructure_heuristic": _microstructure_heuristic,
    }
    fn = _registry.get(strategy_name)
    if fn is None:
        logger.warning(
            "Strategy '%s' not found in registry — using microstructure_heuristic",
            strategy_name,
        )
        return _microstructure_heuristic
    return fn


def _pdf_imports():
    """Import reportlab modules, raising HTTP 503 if not installed."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        return (
            colors,
            A4,
            ParagraphStyle,
            getSampleStyleSheet,
            cm,
            HRFlowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:
        logger.error("PDF generation unavailable: reportlab not installed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="PDF generation unavailable: reportlab not installed — check server logs",
        ) from None


def _pdf_styles(ParagraphStyle, getSampleStyleSheet, colors):
    """Build and return the paragraph style dict for the PDF report."""
    styles = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "Title", parent=styles["Heading1"], fontSize=20, spaceAfter=6, textColor=colors.HexColor("#1e3a5f")
        ),
        "subtitle": ParagraphStyle(
            "Subtitle", parent=styles["Normal"], fontSize=11, textColor=colors.HexColor("#64748b"), spaceAfter=16
        ),
        "section": ParagraphStyle(
            "Section",
            parent=styles["Heading2"],
            fontSize=13,
            spaceBefore=14,
            spaceAfter=6,
            textColor=colors.HexColor("#1e293b"),
        ),
        "body": ParagraphStyle(
            "Body", parent=styles["Normal"], fontSize=10, textColor=colors.HexColor("#334155"), leading=14
        ),
        "disclaimer": ParagraphStyle(
            "Disclaimer", parent=styles["Normal"], fontSize=8, textColor=colors.HexColor("#94a3b8"), leading=11
        ),
    }


def _build_pdf(result: dict) -> bytes:
    """Render a backtest result dict into a PDF and return raw bytes."""
    (
        colors,
        A4,
        ParagraphStyle,
        getSampleStyleSheet,
        cm,
        HRFlowable,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    ) = _pdf_imports()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm
    )

    st = _pdf_styles(ParagraphStyle, getSampleStyleSheet, colors)
    title_style, subtitle_style, section_style, body_style, disclaimer_style = (
        st["title"],
        st["subtitle"],
        st["section"],
        st["body"],
        st["disclaimer"],
    )

    _blue = colors.HexColor("#3b82f6")
    _light = colors.HexColor("#eff6ff")
    _border = colors.HexColor("#cbd5e1")
    _green = colors.HexColor("#16a34a")
    _red = colors.HexColor("#dc2626")

    story = []

    # ── Title block ───────────────────────────────────────────────────────────
    story.append(Paragraph("HOPEFX — Backtest Report", title_style))
    story.append(
        Paragraph(
            f"Strategy: <b>{result['strategy']}</b> &nbsp;·&nbsp; "
            f"Symbol: <b>{result['symbol']}</b> &nbsp;·&nbsp; "
            f"Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            subtitle_style,
        ),
    )
    story.append(HRFlowable(width="100%", thickness=1, color=_border, spaceAfter=12))

    # ── Parameters table ──────────────────────────────────────────────────────
    story.append(Paragraph("Backtest Parameters", section_style))
    params_data = [
        ["Parameter", "Value"],
        ["Strategy", result["strategy"]],
        ["Symbol", result["symbol"]],
        ["Start date", result["start_date"]],
        ["End date", result["end_date"]],
        ["Initial capital", f"${result['initial_capital']:,.2f}"],
        ["Run ID", result["run_id"]],
        ["Status", result["status"].upper()],
    ]
    params_table = Table(params_data, colWidths=[5 * cm, 10 * cm])
    params_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _blue),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BACKGROUND", (0, 1), (-1, -1), _light),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _light]),
                ("GRID", (0, 0), (-1, -1), 0.5, _border),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ],
        ),
    )
    story.append(params_table)
    story.append(Spacer(1, 14))

    # ── Performance summary ───────────────────────────────────────────────────
    story.append(Paragraph("Performance Summary", section_style))

    ret_pct = result.get("total_return_pct", 0)
    ret_color = _green if ret_pct >= 0 else _red

    perf_data = [
        ["Metric", "Value"],
        ["Final equity", f"${result.get('final_equity', 0):,.2f}"],
        ["Total return", f"{ret_pct:+.2f}%"],
        ["Max drawdown", f"-{result.get('max_drawdown_pct', 0):.2f}%"],
        ["Sharpe ratio", f"{result.get('sharpe_ratio', 0):.3f}"],
        ["Total trades", str(result.get("total_trades", 0))],
        ["Win rate", f"{result.get('win_rate_pct', 0):.1f}%"],
    ]
    perf_table = Table(perf_data, colWidths=[7 * cm, 8 * cm])
    perf_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _blue),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _light]),
                ("GRID", (0, 0), (-1, -1), 0.5, _border),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                # Colour the return row
                ("TEXTCOLOR", (1, 2), (1, 2), ret_color),
                ("FONTNAME", (1, 2), (1, 2), "Helvetica-Bold"),
            ],
        ),
    )
    story.append(perf_table)
    story.append(Spacer(1, 20))

    # ── Interpretation ────────────────────────────────────────────────────────
    story.append(Paragraph("Interpretation", section_style))
    sharpe = result.get("sharpe_ratio", 0)
    sharpe_note = (
        "Excellent risk-adjusted returns (Sharpe > 2)."
        if sharpe > 2
        else "Good risk-adjusted returns (Sharpe 1–2)."
        if sharpe > 1
        else "Marginal risk-adjusted returns (Sharpe < 1). Consider parameter tuning."
    )
    dd = result.get("max_drawdown_pct", 0)
    dd_note = (
        "Drawdown is well-controlled (< 10%)."
        if dd < 10
        else "Moderate drawdown (10–20%). Review position sizing."
        if dd < 20
        else "High drawdown (> 20%). Risk management review recommended."
    )
    story.append(Paragraph(f"• Sharpe ratio {sharpe:.2f}: {sharpe_note}", body_style))
    story.append(Paragraph(f"• Max drawdown {dd:.1f}%: {dd_note}", body_style))
    story.append(Spacer(1, 20))

    # ── Disclaimer ────────────────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=0.5, color=_border, spaceAfter=8))
    story.append(
        Paragraph(
            "DISCLAIMER: Past performance is not indicative of future results. "
            "Backtesting results are hypothetical and do not account for slippage, "
            "commissions, or market impact. This report is for informational purposes "
            "only and does not constitute financial advice. Trading involves substantial "
            "risk of loss.",
            disclaimer_style,
        ),
    )

    doc.build(story)
    return buf.getvalue()


# =============================================================================
# FRONTEND COMPATIBILITY ALIASES
# =============================================================================
# The frontend (hooks/useApi.ts) calls /api/backtesting/* but the canonical
# backend prefix is /api/backtest/*.  The aliases below bridge that gap so
# both URL patterns work without changing either the frontend or the primary
# backend routes.

_compat_router = APIRouter(prefix="/api/backtesting", tags=["Backtesting"])


@_compat_router.post("/run", status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def _compat_run_backtest(
    body: BacktestRequest,
    user: TokenPayload = Depends(require_plan("professional")),
) -> dict[str, Any]:
    """Alias: POST /api/backtesting/run → run_backtest."""
    return await run_backtest(body, user)


@_compat_router.get("/results", include_in_schema=False)
async def _compat_list_results(
    limit: int = 20,
    user: TokenPayload = Depends(get_current_user),
) -> list[BacktestResult]:
    """Alias: GET /api/backtesting/list or /results → list_results."""
    return await list_results(_user=user, limit=limit)


# /api/backtesting/list  (same data as /results)
@_compat_router.get("/list", include_in_schema=False)
async def _compat_list2(
    limit: int = 20,
    user: TokenPayload = Depends(get_current_user),
) -> list[BacktestResult]:
    """Alias: GET /api/backtesting/list → list_results."""
    return await list_results(_user=user, limit=limit)


@_compat_router.get("/results/{run_id}", include_in_schema=False)
async def _compat_get_result(
    run_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> BacktestResult:
    """Alias: GET /api/backtesting/results/{id} → get_result."""
    return await get_result(run_id, user)


@_compat_router.get("/walk-forward", include_in_schema=False)
async def _compat_wf_list(
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Alias: GET /api/backtesting/walk-forward → get_latest_walk_forward."""
    return await get_latest_walk_forward(user)


@_compat_router.get("/walk-forward/{run_id}", include_in_schema=False)
async def _compat_wf_get(
    run_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Alias: GET /api/backtesting/walk-forward/{id} → get_walk_forward."""
    return await get_walk_forward(run_id, user)


@_compat_router.post("/walk-forward/run", include_in_schema=False)
async def _compat_wf_run(
    body: BacktestRequest,
    user: TokenPayload = Depends(require_plan("professional")),
) -> dict[str, Any]:
    """Alias: POST /api/backtesting/walk-forward/run → run_backtest (walk-forward mode)."""
    # Delegate to the primary run endpoint; callers may set body.walk_forward = True
    return await run_backtest(body, user)
