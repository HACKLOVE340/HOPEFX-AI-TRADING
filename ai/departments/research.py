# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Research & Intelligence — the first department, and the read-only one.

Spec §4 Cluster A. Implemented before the other three because all four of its
actions move no money: a backtest, a regime read, a news fetch and a
walk-forward validation are all questions, not instructions. That makes it the
safe way to prove the whole path — permission tier, scope gate, handler, audit —
before Markets & Execution, whose `place_order` is the one action in Cluster A
that can lose money.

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
    """
    if not strategy.strip():
        return _unavailable("strategy_required", symbol=symbol)

    try:
        from backtesting.cli_runner import run_backtest as _run
    except Exception as exc:
        return _unavailable(f"backtesting_unavailable: {exc}", strategy=strategy)

    try:
        report = _run(strategy=strategy, symbol=symbol, **kwargs)
    except TypeError as exc:
        # A signature this handler does not match is a wiring fault, not a
        # backtest result. Saying so beats passing whatever it accepted.
        return _unavailable(f"backtest_signature_mismatch: {exc}", strategy=strategy)
    except Exception as exc:
        logger.warning("research.run_backtest: %s on %s failed (%s)", strategy, symbol, exc)
        return _unavailable(f"backtest_failed: {exc}", strategy=strategy, symbol=symbol)

    return {"available": True, "strategy": strategy, "symbol": symbol, "report": report}


def walk_forward_validate(*, symbol: str = "XAUUSD", **_: Any) -> dict[str, Any]:
    """Out-of-sample validation, from the ML package that owns it.

    Reports `available: False` when the walk-forward tooling is not installed in
    this deployment, which is the common case for an API-only container.
    """
    try:
        run_walk_forward = importlib.import_module("ml.walk_forward").run_walk_forward
    except Exception as exc:
        return _unavailable(f"walk_forward_unavailable: {exc}", symbol=symbol)

    try:
        result = run_walk_forward(symbol=symbol)
    except Exception as exc:
        logger.warning("research.walk_forward_validate: %s failed (%s)", symbol, exc)
        return _unavailable(f"walk_forward_failed: {exc}", symbol=symbol)
    return {"available": True, "symbol": symbol, "result": result}


__all__ = ["fetch_market_news", "run_backtest", "score_regime", "walk_forward_validate"]
