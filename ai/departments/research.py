# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Research & Intelligence — observations and governed backtest execution.

Backtests do not place broker orders through this handler, but they execute in
process and temporarily patch pandas globally. The ToolBus therefore requires
approval for this action. The wrapper limits dataset selection to one fixed
historical path, but does not attest or isolate the file. Direct Python calls
bypass the approval gate; neither approval nor this wrapper provides isolation.

**Every handler delegates to code that already exists.** A handler that computes
a plausible-looking number itself would be the defect this audit keeps finding:
an answer nobody measured. Where the underlying call is unavailable — a missing
dependency, an unconfigured feed, a symbol nothing knows — the handler returns
`available: False` and the reason. It never returns a number it did not get.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

logger = logging.getLogger(__name__)


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    """The honest answer when the real call could not be made.

    Deliberately shaped so a caller cannot mistake it for a result: there is no
    score, no equity curve and no headline in it. `available` is the first thing
    a reader sees, and every consumer has to pass it before reaching anything.
    """
    return {"available": False, "reason": reason, **extra}


#: Bars the detector needs. Read from the same variable the router reads, so the
#: council and the router cannot disagree about whether a symbol had enough.
_MIN_BARS_ENV = "REGIME_MIN_BARS"
_UNIVERSE_BARS = 200

# This governed tool currently exposes only the CLI runner's historical default.
# The string is not an attestation of the file's contents or provenance.
_RESEARCH_BACKTEST_DATA_FILE = "data/XAUUSD_5Y.csv"
_RESEARCH_BACKTEST_SYMBOLS = frozenset({"XAUUSD", "XAU/USD", "XAU_USD"})


def _universe_regimes() -> dict[str, Any]:
    """Every approved symbol, measured from its own export — observation only.

    The council used to ask about one symbol and report the answer for the
    platform. The default is now the whole approved universe, and nothing here
    feeds the live router: a regime read from a file that ends on 2026-10-30 is a
    statement about the data, not about the market (see
    `ml/approved_exports.py`, and MASTER_OUTSTANDING §E12 for why the same
    distinction keeps the cached CSVs out of the price path).
    """
    import os

    from ml.approved_exports import approved_symbols, tail_bars
    from strategies.regime_router import REGIME_UNKNOWN, detect_regime

    timeframe = os.getenv("REGIME_DETECT_TIMEFRAME", "H1")
    minimum = int(os.getenv(_MIN_BARS_ENV, "50"))
    universe = approved_symbols(timeframe)
    if not universe:
        return _unavailable(
            f"no_regimes_measured: no approved export at {timeframe} exists for any symbol, "
            "so the detector was never given bars"
        )

    measured: list[dict[str, Any]] = []
    unmeasured: dict[str, str] = {}
    unclassified: dict[str, str] = {}
    for symbol in universe:
        frame, reason = tail_bars(symbol, bars=_UNIVERSE_BARS, timeframe=timeframe)
        if frame is None:
            unmeasured[symbol] = reason
            continue
        if len(frame) < minimum:
            unmeasured[symbol] = f"{len(frame)} bars in the export, the detector needs {minimum}"
            continue
        regime, confidence = detect_regime(frame)
        if regime == REGIME_UNKNOWN:
            # Enough bars and still no classification is a RESULT, not a gap: the
            # detector looked at 200 real bars and could not name a regime. It is
            # kept apart from the symbols it never saw, because the council reads
            # the first as a concern and the second as a missing measurement.
            unclassified[symbol] = (
                f"{len(frame)} bars read, detector returned UNKNOWN "
                f"(confidence {float(confidence):.2f} — it sits between the trend and range thresholds)"
            )
            continue
        measured.append(
            {
                "symbol": symbol,
                "regime": regime,
                "confidence": round(float(confidence), 4),
                "bars": int(len(frame)),
                "as_of": frame.index[-1].isoformat(),
            }
        )
    if not measured:
        gaps = {**unmeasured, **unclassified}
        return _unavailable(
            f"no_regimes_measured: none of {len(universe)} approved symbols could be classified "
            f"({'; '.join(f'{k}: {v}' for k, v in sorted(gaps.items())[:3])})",
            universe=universe,
            unmeasured=unmeasured,
            unclassified=unclassified,
        )
    return {
        "available": True,
        "scope": "approved_universe",
        "timeframe": timeframe,
        "observation_only": True,
        "universe": universe,
        "measured_count": len(measured),
        "regimes": measured,
        "unmeasured": unmeasured,
        "unclassified": unclassified,
        "as_of": max(row["as_of"] for row in measured),
    }


def score_regime(*, symbol: str | None = None, **_: Any) -> dict[str, Any]:
    """The current market regime — for one symbol, or for the whole universe.

    `symbol` given: exactly what the live router is using for that symbol, which
    is `UNKNOWN` when the feed has not supplied enough bars. No symbol: every
    approved export, measured directly, so the council reports the platform rather
    than one instrument. The two answers are deliberately different, and each says
    which it is.
    """
    if not symbol:
        try:
            return _universe_regimes()
        except Exception as exc:
            logger.warning("research.score_regime: universe read failed (%s)", exc)
            return _unavailable(f"universe_read_failed: {type(exc).__name__}: {exc}")

    symbol = str(symbol)
    try:
        from core.regime_router import get_current_regime
    except Exception as exc:
        return _unavailable(f"regime_router_unavailable: {exc}", symbol=symbol)

    try:
        regime = get_current_regime(symbol)
    except Exception as exc:
        logger.warning("research.score_regime: %s failed (%s)", symbol, exc)
        return _unavailable(f"regime_lookup_failed: {exc}", symbol=symbol)

    if not regime:
        # No regime for this symbol is a real answer, and a different one from
        # "the lookup broke". The bare code told an operator nothing they could
        # act on, so the reason names what the detector is waiting for: it is
        # fed bars, not opinions, and below `REGIME_MIN_BARS` it has none.
        import os as _os

        minimum = _os.getenv("REGIME_MIN_BARS", "50")
        return _unavailable(
            f"no_regime_for_symbol: the detector returned no status for {symbol} "
            f"— it needs {minimum} bars of history before it will name a regime",
            symbol=symbol,
        )
    return {"available": True, "symbol": symbol, "regime": regime}


def fetch_market_news(*, days_ahead: int = 7, **_: Any) -> dict[str, Any]:
    """Upcoming economic events, from the calendar the platform already builds."""
    try:
        from news.economic_calendar import fetch_live_calendar
    except Exception as exc:
        return _unavailable(f"calendar_unavailable: {exc}")

    try:
        calendar = fetch_live_calendar(days_ahead=days_ahead)
    except Exception as exc:
        logger.warning("research.fetch_market_news: calendar fetch failed (%s)", exc)
        return _unavailable(f"calendar_fetch_failed: {exc}", days_ahead=days_ahead)

    events = list(getattr(calendar, "events", []) or [])
    return {
        "available": True,
        "days_ahead": days_ahead,
        "event_count": len(events),
        # Titles only. A tool answer is fed to a model, and the whole calendar
        # object is both larger than the question and full of fields the model
        # has no use for.
        "events": [str(getattr(e, "title", "") or "") for e in events[:25]],
    }


def run_backtest(*, strategy: str = "", symbol: str = "XAUUSD", **kwargs: Any) -> dict[str, Any]:
    """Run a backtest through `backtesting/`, the canonical package.

    Refuses without a strategy name rather than picking one: a backtest of
    something the caller did not ask for is a result they will read as theirs.
    The governed wrapper only accepts the fixed historical gold dataset and
    three gold symbol spellings; it does not attest that dataset, verify model
    coverage, or isolate the in-process global guard. Direct calls bypass
    ToolBus approval and kill-switch checks.
    """
    if not isinstance(strategy, str):
        return _unavailable("unsupported_strategy")
    if not strategy.strip():
        return _unavailable("strategy_required", symbol=symbol)

    data_file = kwargs.pop("data_file", _RESEARCH_BACKTEST_DATA_FILE)
    if type(data_file) is not str or data_file != _RESEARCH_BACKTEST_DATA_FILE:
        # Do not pass a caller-controlled path to the loader or echo it back.
        return _unavailable("unsupported_data_file")

    try:
        from backtesting.cli_runner import SUPPORTED_STRATEGIES, run_backtest as _run
    except Exception as exc:
        return _unavailable(f"backtesting_unavailable: {exc}", strategy=strategy)

    if strategy not in SUPPORTED_STRATEGIES:
        return _unavailable("unsupported_strategy")
    if type(symbol) is not str or symbol not in _RESEARCH_BACKTEST_SYMBOLS:
        # The fixed historical file is for gold, not an arbitrary requested market.
        return _unavailable("unsupported_symbol")

    try:
        report = _run(strategy=strategy, symbol=symbol, data_file=_RESEARCH_BACKTEST_DATA_FILE, **kwargs)
    except TypeError as exc:
        # A signature this handler does not match is a wiring fault, not a
        # backtest result. Saying so beats passing whatever it accepted.
        return _unavailable(f"backtest_signature_mismatch: {exc}", strategy=strategy)
    except Exception as exc:
        logger.warning("research.run_backtest: %s on %s failed (%s)", strategy, symbol, exc)
        return _unavailable(f"backtest_failed: {exc}", strategy=strategy, symbol=symbol)

    return {"available": True, "strategy": strategy, "symbol": symbol, "report": report}


def walk_forward_validate(*, symbol: str | None = None, bars: int = 300, n_splits: int = 2, **_: Any) -> dict[str, Any]:
    """Walk-forward validation on one instrument's approved export.

    Two defects lived in this handler until 2026-11-05, and the second hid the
    first. It imported `ml.walk_forward`, a module that has never existed in this
    repository — the implementation is `ml.training.walk_forward_validate`, and it
    takes a frame rather than a symbol. Every call therefore returned
    "walk_forward_unavailable: No module named 'ml.walk_forward'", which reads as
    "not installed in this deployment" and is the reason nobody looked. The
    action was declared, wired, permissioned, audited and unusable.

    The frame comes from the approved exports, so the answer is an observation
    of data that ends on the export's last bar — never a live validation, and
    never a fallback price. `observation_only` says so in the payload.

    No symbol is not a request for gold. A walk-forward trains and tests per
    instrument and takes seconds each, so a survey of the universe is not
    something this call can answer inside a tool timeout; it says which symbols
    are available and refuses, rather than validating XAUUSD and calling that the
    platform's answer.
    """
    if not symbol:
        from ml import approved_exports

        universe = approved_exports.approved_symbols()
        return _unavailable(
            "no_symbol_named: a walk-forward trains and tests one instrument at a time, "
            f"so it needs one — approved symbols are {', '.join(universe) or 'none'}",
            symbols=list(universe),
            observation_only=True,
        )

    from ml import approved_exports

    # Feature engineering consumes the first rows of every fold, so a window that
    # looks long enough by bar count can still complete no folds at all — 160 bars
    # returns "No folds completed". 200 is the smallest window measured here that
    # completes one, and asking for fewer is raised rather than silently failing.
    frame, why = approved_exports.tail_bars(str(symbol), bars=max(int(bars), 200))
    if frame is None:
        return _unavailable(f"no_approved_export: {why}", symbol=symbol, observation_only=True)

    try:
        run_walk_forward = importlib.import_module("ml.training").walk_forward_validate
    except Exception as exc:  # sklearn/pandas missing, not a wrong module name
        return _unavailable(f"walk_forward_unavailable: {type(exc).__name__}: {exc}", symbol=symbol)

    try:
        result = run_walk_forward(frame, n_splits=n_splits)
    except Exception as exc:
        logger.warning("research.walk_forward_validate: %s failed (%s)", symbol, exc)
        return _unavailable(f"walk_forward_failed: {type(exc).__name__}: {exc}", symbol=symbol)

    data_to = frame.index[-1].isoformat() if len(frame.index) else None
    completed = result.get("n_folds_completed") if isinstance(result, dict) else None
    if not isinstance(completed, int) or completed <= 0:
        # `available: True` with an error inside it is the shape that lets a caller
        # read a validation that never ran as a result.
        detail = result.get("error") if isinstance(result, dict) else None
        return _unavailable(
            f"walk_forward_no_folds: {detail or 'the run completed no folds'}",
            symbol=symbol,
            bars=int(len(frame)),
            data_to=data_to,
            observation_only=True,
        )
    fold_note = f" in {completed} fold(s), each tested on a few dozen bars"
    return {
        "available": True,
        "symbol": symbol,
        "bars": int(len(frame)),
        "data_to": data_to,
        "observation_only": True,
        "note": (
            f"computed on {len(frame)} bars of the approved {symbol} export, which ends {data_to}"
            f"{fold_note}; per-fold accuracy on a window this short is noisy, and this is an "
            "observation of that window rather than a live validation"
        ),
        "result": result,
    }


__all__ = ["fetch_market_news", "run_backtest", "score_regime", "walk_forward_validate"]
