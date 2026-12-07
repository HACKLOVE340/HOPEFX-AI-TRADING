#!/usr/bin/env python
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
scripts/measure_component_skill.py
==================================
Measure every directional prediction component's out-of-sample skill against
the base rate, and write ``ml/component_skill_ledger.json`` — the ONLY source
of the weights :mod:`ml.component_skill` gives a component.

Method (the same protocol as docs/audit/2026-09-25-a0-target-research.md)
-------------------------------------------------------------------------
* Data: clean daily XAUUSD from ``data/XAUUSD_40Y.csv`` through the repo
  loader and its A0 gates (``fetch_gold_ohlcv(..., allow_download=False)``).
  No network; yfinance is never called.
* OOS window: every bar dated after ``last - 8 years`` (2018-03-26 → 2026-03-25
  for the committed file), minus the final ``horizon`` bars whose label is not
  yet known.
* Label: ``close[t + h] > close[t]`` with ``h = 5``, the production horizon.
* Component output at bar t is computed from bars ``<= t`` only (the strategy
  sees a trailing window ending at t), mapped to P(up) by
  :func:`ml.component_skill.signal_to_probability`; HOLD is recorded as "no
  view" and scored as 0.5.
* Skill: :func:`ml.oos_skill.oos_skill_metrics` (accuracy against the
  always-majority baseline of the same window, and a moving-block bootstrap
  AUC interval, block = h). Weight: :func:`ml.component_skill.skill_weight`.
* Identity: the sha256 of each component's source file, so an edit to a
  strategy voids its weight until this script is run again.

Components that cannot produce a historical prediction series (no trained
artifact, a live-only data source) are recorded with ``metrics: null`` and the
reason, so the ledger is also the machine-readable inventory.

Usage::

    python scripts/measure_component_skill.py            # write the ledger
    python scripts/measure_component_skill.py --check    # recompute weights from
                                                         # the committed metrics and
                                                         # identities; exit 1 on drift
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

logger = logging.getLogger("measure_component_skill")

HORIZON = 5
OOS_YEARS = 8
#: Years of history to load. Seven is docstring-documented in `fetch_gold_ohlcv`
#: as the nearest clean span: the 40Y file's 2001-2011 region holds 441 bars
#: with impossible OHLC, and a window that reaches them is refused outright.
HISTORY_YEARS = 7
WINDOW = 500
WARMUP = 250
CSV = ROOT / "data" / "XAUUSD_40Y.csv"
#: The symbol being measured. XAUUSD keeps the committed ledger and its data
#: path; any other symbol is read through ml.cached_series (owner rule 2026-11-29).
SYMBOL = "XAUUSD"
#: Set by load_symbol for a non-XAUUSD run: the file and cutoff it measured.
_SOURCE: dict[str, Any] = {}
#: Resamples for the family-corrected bound: its tail is 0.025/m, so 1,000 is too few.
N_BOOT_FAMILY = 5000

#: Components with no historical prediction series, and why. Recorded with
#: ``metrics: null`` so each carries weight 0 and a reason a reader can act on.
UNMEASURABLE: dict[str, tuple[str, str]] = {
    "AdvancedModelPredictor": (
        "model",
        "scores the registry's active artifact; its weight comes from that registry entry "
        "(ml.component_skill.active_model_weight), which records no AUC lower bound — and the "
        "artifact is refused anyway (feature set 1 vs 2, and 30-day staleness)",
    ),
    "AdvancedPredictor": ("model", "same artifact as AdvancedModelPredictor; weighted from the registry entry"),
    "InferenceEngine": ("model", "gated wrapper around AdvancedModelPredictor; weighted from the registry entry"),
    "HybridEnsemblePredictor": (
        "model",
        "its XGB leg is the refused active artifact, lstm_signal.pt does not exist, the RL leg needs "
        "stable_baselines3, and hybrid_meta.pkl was fitted on component outputs never measured out of sample",
    ),
    "LSTMSignalLayer": ("model", "no trained artifact: ml/saved_models/lstm_signal.pt does not exist"),
    "SklearnOnlineLearner": ("model", "learns only from live fills; no persisted state and no OOS record"),
    "OnlineLearnerStore": ("model", "signal-engine online store; not initialised without FEATURE_ONLINE_LEARNING"),
    "DeepEnsembleStore": ("model", "signal-engine deep-ensemble store; no trained artifact"),
    "AdaptiveEdgeSelector": (
        "signal",
        "HOPEFXBrain's optional edge selector (+0.10 confidence boost by constant); injected nowhere in "
        "production and no historical decision series",
    ),
    "MTFAlignment": (
        "signal",
        "HOPEFXBrain's multi-timeframe alignment boost (x1.15 by constant); no out-of-sample record",
    ),
    "DataLayerNudge": (
        "signal",
        "InferenceEngine's sentiment / order-flow / trade-pressure nudge (±0.022 at fixed coefficients); "
        "needs the live data-layer orchestrator and has no historical series to score",
    ),
    "RLAgent": ("model", "PPO artifact exists but has no out-of-sample directional record"),
    "NuclearStrategyAgent": (
        "agent",
        "needs the live Redis tick/bar stream; its shadow backtest approves on the last 30 ticks and 5 bars, "
        "which is not an out-of-sample skill test",
    ),
    "AdvancedAIEnsemble": ("model", "untrained: returns direction 0 / combined_score 0.0 for every input"),
    "RobustPredictor": ("model", "untrained: predict() raises 'Model not trained'"),
    "RegimeConditionalModel": ("model", "no fitted artifact: get_regime_conditional_model() returns None"),
    "MLPipeline": ("model", "no fitted model: predict() raises 'Model not fitted'"),
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_gold(years: int = HISTORY_YEARS) -> Any:
    """The clean window, not the whole file.

    `data/XAUUSD_40Y.csv` holds 441 impossible bars between 2001 and 2011, so
    `fetch_gold_ohlcv` refuses any window that reaches them — correctly, and its
    own docstring points at ``--years 7`` as the nearest clean span to
    ``ml.cached_series.CLEAN_SINCE = 2020-01-01``. This script asked for 40
    years and was therefore refused for as long as the plausibility gate has
    existed, which is why the committed ledger drifted from the code it
    describes: the only way to regenerate it was to widen or override the gate.
    """
    from ml.train_advanced import fetch_gold_ohlcv

    df = fetch_gold_ohlcv("XAUUSD", years, use_cached=True, cached_csv=str(CSV), allow_download=False)
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def default_out(symbol: str) -> Path:
    """Each symbol writes its own ledger; XAUUSD's is the committed one."""
    from ml.component_skill import ledger_path_for

    return ledger_path_for(symbol)


def load_symbol(symbol: str) -> Any:
    """Development rows of *symbol*'s clean window (Gate C: before the frozen test split)."""
    import pandas as pd

    from ml.benchmark.data import FROZEN_TEST_START_TS
    from ml.cached_series import canonical_symbol, clean_since, load_cached_daily

    key = canonical_symbol(symbol)
    if key == "XAUUSD":
        return load_gold()
    series = load_cached_daily(key)  # a close-only symbol is refused here, naming why
    frame = series.frame[series.frame.index >= pd.Timestamp(clean_since(key), tz="UTC")]
    df = frame[frame.index < FROZEN_TEST_START_TS]
    _SOURCE.update(path=Path(series.source), cutoff=str(FROZEN_TEST_START_TS.date()))
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def _strategies() -> dict[str, tuple[type, str]]:
    """Every directional strategy class → how it is driven ("frame" or "stream")."""
    from strategies.bollinger_bands import BollingerBandsStrategy
    from strategies.breakout import BreakoutStrategy
    from strategies.ema_crossover import EMAcrossoverStrategy
    from strategies.its_8_os import ITS8OSStrategy
    from strategies.ma_crossover import MovingAverageCrossover
    from strategies.macd_strategy import MACDStrategy
    from strategies.mean_reversion import MeanReversionStrategy
    from strategies.pullback_strategy import PullbackStrategy
    from strategies.rsi_strategy import RSIStrategy
    from strategies.smc_ict import SMCICTStrategy
    from strategies.stochastic import StochasticStrategy

    frame = (
        BollingerBandsStrategy,
        BreakoutStrategy,
        EMAcrossoverStrategy,
        MACDStrategy,
        MeanReversionStrategy,
        PullbackStrategy,
        RSIStrategy,
        StochasticStrategy,
    )
    stream = (MovingAverageCrossover, SMCICTStrategy, ITS8OSStrategy)
    out: dict[str, tuple[type, str]] = {c.__name__: (c, "frame") for c in frame}
    out.update({c.__name__: (c, "stream") for c in stream})
    return out


def _series_for(cls: type, mode: str, df: Any, idx: list[int]) -> tuple[list[float], int]:
    """P(up) per bar in ``idx`` (None → 0.5), plus the number of bars that raised."""
    from ml.component_skill import signal_to_probability
    from strategies.base import StrategyConfig
    from strategies.registry import STRATEGY_REGISTRY, build

    key = next((k for k, c in STRATEGY_REGISTRY.items() if c is cls), None)
    if key is not None:
        strategy = build(key, SYMBOL, timeframe="1d")  # the registry knows each constructor
    else:
        strategy = cls(StrategyConfig(name=cls.__name__, symbol=SYMBOL, timeframe="1d"))
    out: list[float] = []
    errors = 0
    if mode == "frame":
        frame = df.copy()
        frame["timestamp"] = frame.index
        for i in idx:
            win = frame.iloc[max(0, i - WINDOW + 1) : i + 1]
            if hasattr(strategy, "position"):
                strategy.position = None  # entry view only; exits need a position (A18)
            try:
                p = signal_to_probability(strategy.generate_signal(win))
            except Exception:
                errors += 1
                p = None
            out.append(0.5 if p is None else p)
        return out, errors

    # Streaming strategies keep their own history: feed every bar from warm-up.
    # SMC/ICT and ITS-8-OS read ``prices`` as a list of OHLCV bar dicts (they
    # call ``prices[-1].get("close")``); the live signal engine hands them a
    # list of floats, which is the wrong input (recorded in the audit). They
    # are measured here on the input their code actually requires.
    first = idx[0]
    wanted = set(idx)
    bars = [
        {
            "open": float(o),
            "high": float(h),
            "low": float(lo),
            "close": float(c),
            "volume": float(v),
            "timestamp": ts.isoformat(),
        }
        for ts, o, h, lo, c, v in zip(
            df.index, df["open"], df["high"], df["low"], df["close"], df["volume"], strict=True
        )
    ]
    lookback = 100
    for i in range(max(0, first - WARMUP), idx[-1] + 1):
        bar = {
            "symbol": SYMBOL,
            **bars[i],
            "price": bars[i]["close"],
            "prices": bars[max(0, i - lookback + 1) : i + 1],
        }
        try:
            p = signal_to_probability(strategy.on_bar(bar))
        except Exception:
            errors += 1
            p = None
        if i in wanted:
            out.append(0.5 if p is None else p)
    return out, errors


def measure(only: set[str] | None = None) -> dict[str, Any]:
    import numpy as np

    from ml.component_skill import LEDGER_SCHEMA, skill_weight, source_identity
    from ml.oos_skill import ROUND_DP, block_bootstrap_auc_ci, oos_skill_metrics

    df = load_symbol(SYMBOL)
    close = df["close"].to_numpy()
    last = df.index[-1]
    oos_start = last - dt.timedelta(days=round(365.25 * OOS_YEARS))
    idx = [i for i in range(len(df)) if df.index[i] >= oos_start and i + HORIZON < len(df)]
    y = np.array([int(close[i + HORIZON] > close[i]) for i in idx])
    measured_at = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()

    # Every series first: the family size sets the correction below.
    series: dict[str, tuple[type, str, Any, int, float]] = {}
    for name, (cls, mode) in _strategies().items():
        if only and name not in only:
            continue
        t0 = time.time()
        p, errors = _series_for(cls, mode, df, idx)
        series[name] = (cls, mode, np.array(p), errors, time.time() - t0)

    # Family-wise correction. Measuring m components and weighting whichever
    # clears a 95% bound is m chances for noise to pass; at m = 11, one pass is
    # expected more often than not. The AUC bound the rule reads is therefore
    # the Bonferroni bound (one-sided alpha 0.025 / m); the single-test bound is
    # kept beside it for the reader. The accuracy leg is unchanged.
    m = max(len(series), 1)
    level = 1.0 - 0.05 / m
    components: dict[str, Any] = {}
    for name, (cls, mode, p, errors, secs) in series.items():
        metrics = oos_skill_metrics(y, p, block_len=HORIZON)
        ci = block_bootstrap_auc_ci(y, p, block_len=HORIZON, n_boot=N_BOOT_FAMILY, level=level)
        metrics["oos_auc_ci_low_single_test"] = metrics["oos_auc_ci_low"]
        metrics["oos_auc_ci_low"] = None if ci is None else round(ci[0], ROUND_DP)
        metrics["oos_auc_ci_high"] = None if ci is None else round(ci[1], ROUND_DP)
        metrics["oos_auc_ci_method"] = (
            f"moving-block bootstrap, block={HORIZON}, n_boot={N_BOOT_FAMILY}, Bonferroni over m={m} "
            f"components: {level:.5f} two-sided percentile, seed=42"
        )
        weight, passed, reason = skill_weight(metrics)
        view_rate = round(float(np.mean(p != 0.5)), 4)
        components[name] = {
            "kind": "strategy",
            "driven_by": mode,
            "identity": source_identity(cls),
            "measured_at": measured_at,
            "metrics": metrics,
            "view_rate": view_rate,
            "errors": errors,
            "weight": weight,
            "passed": passed,
            "reason": reason if view_rate > 0 else f"produced no view on any of {len(idx)} OOS bars; {reason}",
        }
        logger.info(
            "%-24s acc=%.4f majority=%.4f auc=%s lo(bonf)=%s lo(single)=%s view=%.2f errors=%d weight=%.4f (%.0fs)",
            name,
            metrics["oos_accuracy"],
            metrics["oos_majority_baseline_accuracy"],
            metrics["oos_auc"],
            metrics["oos_auc_ci_low"],
            metrics["oos_auc_ci_low_single_test"],
            view_rate,
            errors,
            weight,
            secs,
        )
    for name, (kind, why) in UNMEASURABLE.items():
        if only and name not in only:
            continue
        components[name] = {
            "kind": kind,
            "identity": None,
            "measured_at": measured_at,
            "metrics": None,
            "weight": 0.0,
            "passed": False,
            "reason": why,
        }

    return {
        "schema": LEDGER_SCHEMA,
        "generated_by": "scripts/measure_component_skill.py",
        "rule": "ml.component_skill.skill_weight -> ml.oos_skill.skill_over_base_rate_check",
        "window": {
            "data": str((_SOURCE.get("path") or CSV).relative_to(ROOT)),
            "data_sha256": _sha256_file(_SOURCE.get("path") or CSV),
            "oos_start": df.index[idx[0]].date().isoformat(),
            "oos_end": df.index[idx[-1]].date().isoformat(),
            "n": len(idx),
            "horizon": HORIZON,
            "base_rate_up": round(float(y.mean()), 4),
            "family_size": m,
            "auc_bound_level": round(level, 6),
            **({"symbol": SYMBOL, "frozen_test_cutoff": _SOURCE["cutoff"]} if SYMBOL != "XAUUSD" else {}),
        },
        "components": dict(sorted(components.items())),
    }


def check(path: Path) -> int:
    """Recompute each weight from the committed metrics and compare identities."""
    from ml.component_skill import SkillLedger, skill_weight, source_identity

    ledger = SkillLedger.load(path)
    if ledger.load_error:
        print(f"FAIL: ledger unreadable: {ledger.load_error}")
        return 1
    strategies = _strategies()
    problems: list[str] = []
    for name in ledger.names():
        entry = ledger.entry(name) or {}
        w, _, _ = skill_weight(entry.get("metrics"))
        if abs(w - float(entry.get("weight", 0.0))) > 1e-9:
            problems.append(f"{name}: recorded weight {entry.get('weight')} != rule {w}")
        if name in strategies and entry.get("identity") != source_identity(strategies[name][0]):
            problems.append(f"{name}: source changed since measurement — its weight is void until re-measured")
    for name in strategies:
        if name not in ledger.names():
            problems.append(f"{name}: strategy has no ledger entry")
    for row in ledger.table():
        print(f"{row['name']:<26} weight={row['weight']:<8} {row['reason'][:90]}")
    if problems:
        print("\n".join(["", "DRIFT:", *problems]))
        return 1
    print(f"\nOK: {len(ledger.names())} components; weights agree with the rule and every strategy identity matches")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbol", default="XAUUSD", help="symbol to measure (default XAUUSD, the committed ledger)")
    ap.add_argument("--all-symbols", action="store_true", help="measure every symbol ml.cached_series registers")
    ap.add_argument("--out", default=None, help="ledger path (default: the symbol's own ledger)")
    ap.add_argument("--check", action="store_true", help="verify the committed ledger instead of measuring")
    ap.add_argument("--only", nargs="*", help="measure only these components (for tests)")
    args = ap.parse_args(argv)
    if args.all_symbols:
        from ml.cached_series import DEFAULT_FILES

        rc = 0
        for sym in sorted(DEFAULT_FILES):
            rc |= main([a for a in (argv or sys.argv[1:]) if a != "--all-symbols"] + ["--symbol", sym])
        return rc
    global SYMBOL
    from ml.cached_series import canonical_symbol

    SYMBOL = canonical_symbol(args.symbol)
    _SOURCE.clear()
    if args.out is None:
        args.out = str(default_out(SYMBOL))
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for noisy in ("strategies", "ml", "data_layer"):
        logging.getLogger(noisy).setLevel(logging.CRITICAL)
    if args.check:
        return check(Path(args.out))
    ledger = measure(set(args.only) if args.only else None)
    Path(args.out).write_text(json.dumps(ledger, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    passed = [n for n, e in ledger["components"].items() if e["passed"]]
    print(f"wrote {args.out}: {len(ledger['components'])} components, {len(passed)} with skill: {passed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
