#!/usr/bin/env python3
# Copyright (c) 2025-2026
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/train_advanced.py
====================
Production XAUUSD direction model: 200+ features, clean 26-year data
(data/XAUUSD_40Y.csv — the default; the uncapped 50-year file is not selected
automatically, see ``_assert_price_history_is_plausible``), 3-year OOS.

Architecture
------------
1. Extended feature engineering (features_extended.py — 200+ features):
   - Base 100: price-action, swing, MTF momentum, volatility, microstructure,
     calendar, trend, Hurst, COT proxy, intermarket, macro, regime
   - Extended 100+: order-flow delta/VWAP, fractal geometry (HFD/DFA/Lyapunov/
     ApEn/permutation entropy), regime-adaptive interactions (RSI/MACD/BB/Ichimoku)
2. Filtered target: only train on bars with meaningful moves (>= 0.25 ATR)
   → abstain rate ~27.5%; model signals only on high-confidence bars
3. Stacking ensemble: XGBoost + LightGBM + RandomForest + ExtraTrees
   → meta-learner: LogisticRegression with calibration
4. Walk-forward cross-validation (TimeSeriesSplit, 8 folds)
5. Probability calibration (isotonic regression)
6. Held-out OOS evaluation with one-sided binomial p-value (H0: acc <= 0.5)
7. Sharpe SE gate: requires N >= 600 trades before Sharpe is credible (SE <= 0.09)

Sharpe significance gate
------------------------
  N=48 trades: Sharpe SE ≈ ±0.21 — NOT statistically robust.
  Target N=600 via multi-symbol backtest before treating Sharpe as credible.
  Gate: training blocks live deployment until N >= 600 OOS trades confirmed.
  Formula: SE(SR) ≈ sqrt((1 + 0.5*SR²) / T)

Usage
-----
    python ml/train_advanced.py --years 50 --oos-years 3   # production run
    python ml/train_advanced.py --years 50 --oos-years 3 --stacking  # full ensemble
    python ml/train_advanced.py --years 8  --no-macro      # quick smoke-test
    python ml/train_advanced.py --smoke                    # CI smoke test

Output
------
    ml/saved_models/advanced_oos.pkl              (live inference model)
    ml/saved_models/stacking_ensemble.pkl         (final full-data model)
    ml/saved_models/advanced_training_report.json (metrics + feature list)
    ml/saved_models/advanced_oos_meta.json        (sharpe gate + accuracy SE)
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import hashlib
import shutil
import sys
import warnings
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from pathlib import Path

joblib = importlib.import_module("joblib")
import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
MODEL_DIR = ROOT / "ml" / "saved_models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

import os as _os
from typing import Any

from ml.oos_skill import base_rate_baselines
from math import isfinite as math_isfinite
from collections.abc import Mapping

# When HOPEFX_CI=1 (set by tests/conftest.py) use minimal model params so
# every test that trains a model finishes well within the 20 s timeout.
_CI = _os.environ.get("HOPEFX_CI", "0") == "1"
_N_EST = 20 if _CI else None  # None → use per-call default
_CV = 2 if _CI else 3


# ─────────────────────────────────────────────────────────────────────────────
# Data fetching
# ─────────────────────────────────────────────────────────────────────────────


class CorruptTrainingDataError(RuntimeError):
    """Raised when a training source contains implausible price history."""


def _assert_ohlc_integrity_for_training(df, source) -> None:
    """Refuse training input whose bars are structurally impossible.

    Training runs ``validate_ohlcv`` with ``strict=True`` and
    ``drop_bad_rows=False``: any NaN OHLC value, inverted bar, OHLC-consistency
    violation, non-positive price, out-of-order timestamp or future timestamp
    raises ``CorruptTrainingDataError``. Rows are never silently dropped on this
    path, because a dropped bar leaves a gap the model would train across.

    The absolute price band is deliberately NOT applied here. The XAUUSD band
    ($500-$10,000) would refuse genuine gold prices before about 2005 (gold
    traded near $270-$450 in 2000-2004), which is a false refusal. Only
    price-level-independent checks run. Overrides are the same as for the
    plausibility gate: ``TRAIN_ALLOW_CORRUPT_HISTORY=true``.
    """
    from data_layer.orchestrator import PriceSanityError, TemporalOrderError, validate_ohlcv

    frame = df.copy()
    frame.columns = [str(c).lower() for c in frame.columns]
    ohlc = ["open", "high", "low", "close"]
    missing = [c for c in ohlc if c not in frame.columns]
    if missing:
        raise CorruptTrainingDataError(f"Refusing to train on {source}: missing columns {missing}.")
    nan_rows = int((~frame[ohlc].notna().all(axis=1)).sum())  # rows with any NaN OHLC value
    if nan_rows:
        raise CorruptTrainingDataError(
            f"Refusing to train on {source}: {nan_rows} of {len(frame)} bars have NaN in OHLC. "
            "Training does not drop rows; fix or narrow the source window."
        )
    try:
        # symbol="" selects the default (0, 1e6) band: positivity still checked, XAU band not applied.
        validate_ohlcv(frame, symbol="", strict=True, drop_bad_rows=False)
    except (PriceSanityError, TemporalOrderError) as exc:
        raise CorruptTrainingDataError(
            f"Refusing to train on {source}: {exc}\n"
            "Training refuses bad bars by default and does not drop them.\n"
            "  Narrow the window to a clean span: --years 7 (from 2019-10-29; the documented\n"
            "  training window is ml.cached_series.CLEAN_SINCE = 2020-01-01),\n"
            "  or repair the source.\n"
            "  Override: TRAIN_ALLOW_CORRUPT_HISTORY=true"
        ) from exc


def _normalise_close_only_source(df, csv_path) -> tuple[pd.DataFrame, bool]:
    """Return ``(frame, close_only)`` with a usable OHLC shape.

    The LBMA gold PM fix is one official price per day: the published history
    is close-only, and there is no open, high or low to recover from it. This
    widens such a frame to the five columns the rest of the pipeline indexes by
    name, filling the missing three with the fix itself, and reports that it
    did so.

    The flag is returned rather than stashed on the frame because the
    plausibility gate needs it: every bar of a close-only series is flat by
    construction, so the flat-bar test would measure the representation
    instead of the data.
    """
    if "close" not in df.columns:
        for alias in ("gold_pm_usd", "value", "price"):
            if alias in df.columns:
                df = df.rename(columns={alias: "close"})
                break
    if "close" not in df.columns:
        raise ValueError(
            f"{csv_path}: no close column (looked for close/gold_pm_usd/value/price); found {list(df.columns)}"
        )

    close_only = not {"open", "high", "low"}.issubset(df.columns)
    if close_only:
        for col in ("open", "high", "low"):
            if col not in df.columns:
                df[col] = df["close"]
        if "volume" not in df.columns:
            df["volume"] = 0.0
        logger.info(
            "%s: close-only series (one official fix per day); open/high/low "
            "set to the fix. Flat bars are expected here, not a gap-fill.",
            csv_path,
        )

    if (df["close"] <= 0).any():
        dropped = int((df["close"] <= 0).sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
        df = df[df["close"] > 0]
        logger.warning("%s: dropped %d bars with non-positive close", csv_path, dropped)

    return df, close_only


def _assert_price_history_is_plausible(df, csv_path, *, close_only_source: bool = False) -> None:
    """Refuse to train on a price series containing impossible moves or
    manufactured bars.

    Two independent checks, either of which can refuse the whole window —
    a window with zero single-bar spikes can still be mostly synthetic, and
    the reverse. Neither implies the other.

    **1. Single-bar spikes.** ``data/XAUUSD_50Y.csv``'s pre-2000 daily bars
    move more than 20% in a single day 23.5% of the time — one by 518%. Its
    1990 rows dip to $81 in a year gold traded near $380; its 1999 rows dip to
    $56. ``api/trading.py`` already declines to serve this same file to charts,
    with a comment saying its "pre-2000 bars are corrupted (isolated bad prints,
    e.g. $43 when gold was ~$270), which would feed bad data into charts."

    **2. Manufactured flat bars.** The same file's 2016+ bars are 37% flat
    prints (open == high == low == close) priced at that month's mean close —
    future information, since a month's mean is only knowable once the month
    has finished, and those bars agree with the next 5-bar move 65.1% of the
    time. No single-bar move is large enough to look like a spike, so check 1
    passed on this window for years — which is exactly why the plausibility
    gate used to accept any window of 10 years or less: the corruption it
    protected against and the corruption actually there were different shapes.
    See ``docs/audit/2026-09-24-a0-no-edge-investigation.md`` D2/Q4.3 and
    ``data_layer.validation.detect_synthetic_bars``.

    So the corruption was known and the chart was defended from it, while
    training loaded the file by preference and no stage of the pipeline
    looked. The model's reported 57.34% out-of-sample accuracy was measured
    over a history a third to a quarter of which never happened, depending on
    the window.

    This raises rather than filtering. Dropping a third of the bars would
    leave a series with silent gaps and train on it anyway, which replaces a
    visible problem with an invisible one. Choosing the data is the operator's
    call — ``data/XAUUSD_40Y.csv`` covers 2000→2026 with zero implausible
    moves and a flat-bar rate an order of magnitude below either gate's
    threshold — and the message says so.

    ``TRAIN_MAX_SPIKE_RATE`` / ``TRAIN_MAX_FLAT_BAR_RATE`` raise the
    respective tolerance for a deliberate run; ``TRAIN_ALLOW_CORRUPT_HISTORY=
    true`` disables both gates entirely.

    ``close_only_source`` is for a series that publishes one official fix per
    day and no intrabar range — the LBMA PM fix is the case in point. Its bars
    are flat at the source because there was never a high or a low to record,
    so the flat-bar gate would measure the representation instead of the data
    and reject a perfectly good history. The flat check is therefore skipped
    for these sources, and only these; the period-mean signal is still
    computed and logged, and the spike check — the one that actually tests
    whether prices moved impossibly — still runs at full strength. Callers
    must pass this explicitly; it is never inferred from the frame, because a
    frame that merely *looks* close-only is exactly the gap-fill this gate
    exists to catch.
    """
    import os as _os

    if _os.getenv("TRAIN_ALLOW_CORRUPT_HISTORY", "").strip().lower() in ("1", "true", "yes"):
        logger.warning("TRAIN_ALLOW_CORRUPT_HISTORY set — skipping price-history sanity gate")
        return

    try:
        from data_layer.orchestrator import (
            MAX_PLAUSIBLE_FLAT_BAR_RATE,
            SYNTHETIC_MEAN_TOLERANCE,
            detect_price_spikes,
            detect_synthetic_bars,
        )
    except ImportError:  # pragma: no cover - data_layer is always present in-repo
        return

    # ── 1. Single-bar spikes ────────────────────────────────────────────────
    spike_report = detect_price_spikes(df)
    if spike_report["spike_count"]:
        threshold = float(_os.getenv("TRAIN_MAX_SPIKE_RATE", "0.002"))
        detail = (
            f"{spike_report['spike_count']} of {spike_report['total_bars']} bars "
            f"({spike_report['spike_rate'] * 100:.2f}%) move more than 20% in one bar; "
            f"largest move {spike_report['max_abs_return'] * 100:.0f}%. "
            f"Worst: {spike_report['worst']}"
        )
        if spike_report["spike_rate"] > threshold:
            clean_hint = ""
            if spike_report.get("first_clean_index"):
                clean_hint = f" History appears clean from {spike_report['first_clean_index']} onward."
            raise CorruptTrainingDataError(
                f"Refusing to train on {csv_path}: {detail}.{clean_hint}\n"
                "A bar that moves 500% in one session is not data.\n"
                "  Clean source:  --cached-csv data/XAUUSD_40Y.csv --years 7\n"
                "                 (from 2019-10-29; 2001-2011 has bar-integrity violations; CLEAN_SINCE is 2020-01-01)\n"
                "  Override:      TRAIN_MAX_SPIKE_RATE=<rate> or TRAIN_ALLOW_CORRUPT_HISTORY=true"
            )
        logger.warning("Price history sanity: %s — %s", csv_path, detail)

    # ── 2. Manufactured flat bars ───────────────────────────────────────────
    flat_threshold = float(_os.getenv("TRAIN_MAX_FLAT_BAR_RATE", str(MAX_PLAUSIBLE_FLAT_BAR_RATE)))
    synth_report = detect_synthetic_bars(df)
    if synth_report["flat_count"]:
        detail = (
            f"{synth_report['flat_count']} of {synth_report['total_bars']} bars "
            f"({synth_report['flat_rate'] * 100:.1f}%) are flat (open=high=low=close); "
            f"{synth_report['mean_matched_count']} of those "
            f"({synth_report['mean_matched_rate'] * 100:.1f}% of all bars) also sit within "
            f"{SYNTHETIC_MEAN_TOLERANCE * 100:.1f}% of their calendar month's mean close — a "
            "pattern consistent with a manufactured gap-fill, not a real thin session."
        )
        if close_only_source:
            # Flat by construction, not by manufacture: keep the diagnostic,
            # skip the refusal. The spike check above already tested the
            # close series for impossible moves.
            logger.info(
                "Price history sanity: %s — close-only source, flat-bar gate not applicable (%s)",
                csv_path,
                detail,
            )
        elif synth_report["flat_rate"] > flat_threshold:
            window = f"{df.index[0]} → {df.index[-1]}" if len(df) else "(empty)"
            raise CorruptTrainingDataError(
                f"Refusing to train on {csv_path} (window {window}): {detail}\n"
                f"That exceeds the {flat_threshold * 100:.0f}% flat-bar threshold for plausible "
                "real market data.\n"
                "  Clean source:  --cached-csv data/XAUUSD_40Y.csv --years 7\n"
                "                 (from 2019-10-29; 2001-2011 has bar-integrity violations; CLEAN_SINCE is 2020-01-01)\n"
                "  Override:      TRAIN_MAX_FLAT_BAR_RATE=<rate> or TRAIN_ALLOW_CORRUPT_HISTORY=true"
            )
        logger.warning("Price history sanity: %s — %s", csv_path, detail)

    # ── 3. Bar integrity (refuse by default; drop_bad_rows=False) ───────────
    # Runs last so the spike and flat-bar messages, which quantify the problem,
    # are reported first when they apply.
    _assert_ohlc_integrity_for_training(df, csv_path)


def fetch_gold_ohlcv(
    symbol: str,
    years: int,
    use_cached: bool = False,
    cached_csv: str | None = None,
    allow_download: bool = True,
    exclude_synthetic: bool = True,
) -> pd.DataFrame:
    """Load XAUUSD OHLCV from the bundled long-history CSV, Yahoo Finance fallback.

    Synthetic bars are dropped by default (2026-12-13): flat bars (open == high ==
    low == close, close-only or gap fills) and rows a file tags ``is_synthetic``
    or cannot prove real, per ``core.bar_provenance``. The plausibility gate runs
    first, on the bars as recorded, so a file full of fills is still refused rather
    than quietly thinned. ``exclude_synthetic=False`` keeps them, for reproducing a
    figure recorded with them in.

    No broker dependency: the training data source is the local multi-decade CSV
    (40+ years of daily gold) so a full retrain is reproducible offline and does
    not require OANDA (or any) credentials. Yahoo Finance (``GC=F``) remains a
    last-resort fallback only when the cache is missing.

    Priority order
    --------------
    1. Cached CSV on disk — default ``data/XAUUSD_40Y.csv`` (2000→2026, but it has
       441 bars of impossible OHLC in 2001-2011, so a window reaching them is refused;
       ``--years 7`` is the nearest clean window to ``CLEAN_SINCE`` (2020-01-01);
       ``data/XAUUSD_50Y.csv`` is deliberately **not** an automatic candidate —
       37% of its bars from 2016 onward are manufactured flat prints (see
       ``_assert_price_history_is_plausible``). Passing it explicitly via
       ``cached_csv`` still reaches the same plausibility gate, which refuses
       a contaminated window rather than silently training on it.
    2. Yahoo Finance daily (``GC=F``) — last-resort long-history fallback.

    Parameters
    ----------
    symbol      : Yahoo Finance ticker used only for the fallback path (e.g. ``"GC=F"``).
    years       : Years of history to keep (date-filtered from the CSV).
    use_cached  : If True, load from ``cached_csv`` before any download (default path).
    cached_csv  : Path to cached CSV. When given it is the ONLY file tried: the
                  operator named it, and walking on to another file when it
                  yields nothing is how the corrupt file got trained on.
                  When omitted: ``data/XAUUSD_40Y.csv`` only.
                  ``data/XAUUSD_50Y.csv`` is never selected automatically; named
                  explicitly it still passes through the plausibility gate,
                  which refuses its contaminated windows.
    allow_download : When False, the Yahoo fallback is refused with
                  ``FileNotFoundError`` instead of reached. ``GC=F`` is COMEX
                  futures, not XAUUSD spot, so a retrain that must train on
                  spot passes False (``--no-download``).
    """
    # ── 1. Cached CSV (the default, broker-free data source) ───────────────────
    if use_cached:
        # Prefer the FROZEN dataset. The raw CSV carries 463 bars (7.01%) with
        # impossible OHLC geometry and 31 weekend bars, so training directly on it
        # means every accuracy figure is measured on bars that cannot have existed
        # — and because the raw file can be repaired between runs, a result that
        # moves may have moved because the BARS moved. `data/frozen/` is repaired
        # once, carries a digest, and reproduces byte-for-byte; see
        # `scripts/freeze_market_dataset.py`.
        #
        # The frozen file is preferred but not required: a checkout that predates
        # it, or an operator who deliberately points `--cached-csv` elsewhere, must
        # still work. When it is used, that is logged with its digest so a run can
        # be tied to the exact bytes it saw.
        _frozen = ROOT / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
        if cached_csv:
            candidates = [cached_csv]
        elif _frozen.exists():
            candidates = [str(_frozen)]
            logger.info(
                "Training data: using frozen dataset %s (preferred over the raw CSV; "
                "the raw file fails 2 blocking dataset-audit checks)",
                _frozen,
            )
        else:
            candidates = [str(ROOT / "data" / "XAUUSD_40Y.csv")]
            logger.warning(
                "Training data: frozen dataset absent, falling back to the RAW CSV "
                "(%s). That file carries 463 impossible OHLC bars and 31 weekend "
                "bars; results measured on it are not comparable with frozen-dataset "
                "results. Run scripts/freeze_market_dataset.py to create it.",
                ROOT / "data" / "XAUUSD_40Y.csv",
            )
        for csv_candidate in candidates:
            if not csv_candidate:
                continue
            csv_path = Path(csv_candidate)
            if csv_path.exists():
                logger.info("Loading cached OHLCV from %s", csv_path)
                df = pd.read_csv(csv_path, index_col=0, parse_dates=True)
                df.columns = [c.lower() for c in df.columns]
                df, close_only_source = _normalise_close_only_source(df, csv_path)
                cutoff = datetime.now(UTC) - timedelta(days=years * 365)
                cache_index = pd.DatetimeIndex(df.index)
                cutoff = cutoff if cache_index.tz is not None else cutoff.replace(tzinfo=None)
                df = df.loc[cache_index >= pd.Timestamp(cutoff)]
                if not df.empty:
                    logger.info(
                        "Loaded %d bars from cache (%s → %s)",
                        len(df),
                        df.index[0].date(),
                        df.index[-1].date(),
                    )
                    _assert_price_history_is_plausible(df, csv_path, close_only_source=close_only_source)
                    return _without_synthetic_bars(df, csv_path) if exclude_synthetic else df
                logger.warning("Cached CSV empty after date filter — trying next source")

    # ── 2. Yahoo Finance daily fallback (only when the cache is unavailable) ───
    if not allow_download:
        tried = cached_csv if cached_csv else "data/XAUUSD_50Y.csv, data/XAUUSD_40Y.csv"
        raise FileNotFoundError(
            f"No usable cached OHLCV in {tried} for the last {years} years, and download is "
            f"forbidden: refusing the Yahoo Finance fallback ({symbol}), which is futures, not XAUUSD spot."
        )
    logger.info("Falling back to Yahoo Finance daily data for %s", symbol)
    yf = importlib.import_module("yfinance")

    end = datetime.now(UTC)
    start = end - timedelta(days=years * 365)
    logger.info("Downloading %s  %s → %s", symbol, start.date(), end.date())

    raw = yf.download(
        symbol,
        start=start.strftime("%Y-%m-%d"),
        end=end.strftime("%Y-%m-%d"),
        interval="1d",
        progress=False,
        auto_adjust=True,
    )
    if raw.empty:
        raise ValueError(f"No data returned for {symbol}")

    # Flatten MultiIndex columns if present
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = [c[0].lower() for c in raw.columns]
    else:
        raw.columns = [c.lower() for c in raw.columns]

    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    logger.info("Downloaded %d bars for %s (Yahoo Finance daily)", len(raw), symbol)
    _assert_price_history_is_plausible(raw, f"yahoo:{symbol}")
    return _without_synthetic_bars(raw, f"yahoo:{symbol}") if exclude_synthetic else raw


def _without_synthetic_bars(df: pd.DataFrame, source: Any) -> pd.DataFrame:
    """``df`` minus the bars ``core.bar_provenance`` tags synthetic, logged with the count."""
    from core.bar_provenance import drop_synthetic_bars

    kept, counts = drop_synthetic_bars(df)
    if counts:
        logger.info(
            "Training data: dropped %d synthetic bar(s) from %s (%s); pass exclude_synthetic=False to keep them",  # healer: ignore
            sum(counts.values()),
            source,
            ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
        )
    return kept


def fetch_macro(start: datetime, end: datetime) -> pd.DataFrame | None:
    """Fetch macro data (DXY, VIX, yields, SPX)."""
    try:
        from ml.macro_features import fetch_macro_history

        df = fetch_macro_history(start, end, interval="1d")
        if df.empty:
            logger.warning("Macro data returned empty — skipping")
            return None
        logger.info("Macro data: %d rows, %d columns", len(df), df.shape[1])
        return df
    except Exception as exc:
        logger.warning("Macro fetch failed: %s", exc)
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Model building
# ─────────────────────────────────────────────────────────────────────────────


def _build_base_models():
    """Return list of (name, estimator) base learners."""
    import xgboost as xgb

    ensemble = importlib.import_module("sklearn.ensemble")
    ExtraTreesClassifier = ensemble.ExtraTreesClassifier
    GradientBoostingClassifier = ensemble.GradientBoostingClassifier
    RandomForestClassifier = ensemble.RandomForestClassifier

    _ne = _N_EST or 600  # CI: 20, prod: 600
    _rf = _N_EST or 500
    _gb = _N_EST or 300

    models = [
        (
            "xgb",
            xgb.XGBClassifier(
                n_estimators=_ne,
                max_depth=3 if _CI else 5,
                learning_rate=0.1 if _CI else 0.03,
                subsample=0.75,
                colsample_bytree=0.75,
                min_child_weight=3,
                gamma=0.05,
                reg_alpha=0.1,
                reg_lambda=1.5,
                eval_metric="logloss",
                random_state=42,
                n_jobs=1,
            ),
        ),
        (
            "rf",
            RandomForestClassifier(
                n_estimators=_rf,
                max_depth=10,
                min_samples_leaf=5,
                max_features="sqrt",
                class_weight="balanced",
                random_state=42,
                n_jobs=1,
            ),
        ),
        (
            "et",
            ExtraTreesClassifier(
                n_estimators=_rf,
                max_depth=10,
                min_samples_leaf=5,
                max_features="sqrt",
                class_weight="balanced",
                random_state=42,
                n_jobs=1,
            ),
        ),
        (
            "gbm",
            GradientBoostingClassifier(
                n_estimators=_gb,
                max_depth=4,
                learning_rate=0.05,
                subsample=0.8,
                min_samples_leaf=5,
                random_state=42,
            ),
        ),
    ]

    # LightGBM if available
    try:
        import lightgbm as lgb

        models.append(
            (
                "lgbm",
                lgb.LGBMClassifier(
                    n_estimators=_ne,
                    max_depth=3 if _CI else 5,
                    learning_rate=0.1 if _CI else 0.03,
                    subsample=0.75,
                    colsample_bytree=0.75,
                    min_child_samples=10,
                    reg_alpha=0.1,
                    reg_lambda=1.5,
                    class_weight="balanced",
                    random_state=42,
                    n_jobs=1,
                    verbose=-1,
                ),
            ),
        )
        logger.info("LightGBM available — added to ensemble")
    except ImportError:
        logger.info("LightGBM not installed — using 4-model ensemble")

    return models


def build_stacking_ensemble():
    """
    Build a stacking classifier:
      Base: XGBoost + RF + ExtraTrees + GBM [+ LightGBM]
      Meta: Calibrated LogisticRegression
    """
    CalibratedClassifierCV = importlib.import_module("sklearn.calibration").CalibratedClassifierCV
    StackingClassifier = importlib.import_module("sklearn.ensemble").StackingClassifier
    LogisticRegression = importlib.import_module("sklearn.linear_model").LogisticRegression
    Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
    StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

    base_models = _build_base_models()

    meta = LogisticRegression(
        C=0.5,
        max_iter=1000,
        solver="lbfgs",
        random_state=42,
    )

    stacker = StackingClassifier(
        estimators=base_models,
        final_estimator=meta,
        cv=2 if _CI else 5,
        stack_method="predict_proba",
        passthrough=True,  # also pass original features to meta-learner
        n_jobs=1,
    )

    # Wrap in calibration for reliable probability estimates
    calibrated = CalibratedClassifierCV(stacker, method="isotonic", cv=_CV)

    # Full pipeline with scaling
    pipeline = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("model", calibrated),
        ],
    )

    return pipeline


# ─────────────────────────────────────────────────────────────────────────────
# Walk-forward evaluation
# ─────────────────────────────────────────────────────────────────────────────


def walk_forward_eval(
    X: pd.DataFrame,
    y: pd.Series,
    n_splits: int = 8,
    horizon: int = 1,
) -> dict:
    """
    Walk-forward cross-validation with the stacking ensemble.
    Uses a simpler (faster) model for CV to avoid O(n²) fitting time.

    The label at bar t is a forward return over ``horizon`` bars
    (close[t+horizon]), so the last ``horizon`` training labels overlap the
    validation window. We purge that overlap by setting the TimeSeriesSplit
    ``gap`` to ``horizon`` — without it the reported CV accuracy is inflated by
    look-ahead leakage. (gap=horizon is the minimum purge; horizon=1 reproduces
    the previous behaviour exactly.)
    """
    import xgboost as xgb

    metrics = importlib.import_module("sklearn.metrics")
    accuracy_score, f1_score, roc_auc_score = (
        metrics.accuracy_score,
        metrics.f1_score,
        metrics.roc_auc_score,
    )
    TimeSeriesSplit = importlib.import_module("sklearn.model_selection").TimeSeriesSplit
    Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
    StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

    gap = max(int(horizon), 1)
    tscv = TimeSeriesSplit(n_splits=n_splits, gap=gap)
    logger.info("Walk-forward CV: %d splits, purge gap=%d bars (horizon=%d)", n_splits, gap, horizon)
    fold_results = []

    # Use plain XGBoost for CV — no calibration wrapper so each fold trains
    # a single model rather than 3 inner CV models. Calibration is applied
    # only to the final model (train_final_model). This makes walk-forward
    # CV ~3× faster on large datasets (50-year, 4000+ bars × 120+ features).
    def _cv_model():
        base = xgb.XGBClassifier(
            n_estimators=_N_EST or 300,
            max_depth=3 if _CI else 5,
            learning_rate=0.1 if _CI else 0.05,
            subsample=0.75,
            colsample_bytree=0.75,
            min_child_weight=3,
            eval_metric="logloss",
            random_state=42,
            n_jobs=1,
        )
        return Pipeline([("scaler", StandardScaler()), ("model", base)])

    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

        if len(y_train.unique()) < 2:
            logger.warning("Fold %d: only one class in training — skipping", fold + 1)
            continue

        model = _cv_model()
        model.fit(X_train, y_train)

        preds = model.predict(X_test)
        proba = model.predict_proba(X_test)[:, 1]

        acc = accuracy_score(y_test, preds)
        f1 = f1_score(y_test, preds, zero_division=0)
        try:
            auc = roc_auc_score(y_test, proba)
        except ValueError:
            auc = 0.5

        fold_results.append(
            {
                "fold": fold + 1,
                "train_size": len(train_idx),
                "test_size": len(test_idx),
                # Baselines on this fold's own window (A0 fix #8): fold base
                # rates ranged 0.40-0.64 in the dry run, so bare accuracy
                # across folds compared different bars.
                **base_rate_baselines(y_test, preds),
                "accuracy": round(acc, 4),
                "f1": round(f1, 4),
                "auc": round(auc, 4),
            },
        )
        logger.info(
            "Fold %d/%d  acc=%.3f  f1=%.3f  auc=%.3f  train=%d  test=%d",
            fold + 1,
            n_splits,
            acc,
            f1,
            auc,
            len(train_idx),
            len(test_idx),
        )

    if not fold_results:
        return {"error": "no valid folds"}

    accs = [r["accuracy"] for r in fold_results]
    f1s = [r["f1"] for r in fold_results]
    aucs = [r["auc"] for r in fold_results]

    # ttest_1samp returns NaN when there is only one fold (std=0); fall back
    # to a neutral p_value of 1.0 so callers always get a valid float in [0,1].
    if len(accs) >= 2:
        t_stat, p_value = stats.ttest_1samp(accs, 0.5)
        if np.isnan(p_value):
            t_stat, p_value = 0.0, 1.0
    else:
        t_stat, p_value = 0.0, 1.0

    balanced = [r["balanced_accuracy"] for r in fold_results if r["balanced_accuracy"] is not None]
    majority = [r["majority_baseline_accuracy"] for r in fold_results]
    return {
        "folds": fold_results,
        "mean_accuracy": round(float(np.mean(accs)), 4),
        "mean_balanced_accuracy": round(float(np.mean(balanced)), 4) if balanced else None,
        "mean_majority_baseline_accuracy": round(float(np.mean(majority)), 4),
        "folds_beating_majority": sum(r["accuracy"] > r["majority_baseline_accuracy"] for r in fold_results),
        "folds_prior_shift_flagged": sum(bool(r["prior_shift_flagged"]) for r in fold_results),
        "std_accuracy": round(float(np.std(accs)), 4),
        "mean_f1": round(float(np.mean(f1s)), 4),
        "mean_auc": round(float(np.mean(aucs)), 4),
        "t_stat": round(float(t_stat), 4),
        "p_value": round(float(p_value), 4),
        "significant": bool(p_value < 0.05 and np.mean(accs) > 0.55),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Final model training
# ─────────────────────────────────────────────────────────────────────────────


def _purged_holdout_split(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    train_pct: float,
    horizon: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series, dict]:
    """Chronological final holdout with a purge equal to the forward-label horizon."""
    if len(X) != len(y):
        raise ValueError("X and y must contain the same number of rows")
    if not 0.0 < train_pct < 1.0:
        raise ValueError("train_pct must be strictly between 0 and 1")
    if int(horizon) < 1:
        raise ValueError("horizon must be at least 1")

    split = int(len(X) * train_pct)
    purge_gap = int(horizon)
    train_end = split - purge_gap
    if train_end <= 0 or split >= len(X):
        raise ValueError("purged holdout leaves an empty train or test partition")

    return (
        X.iloc[:train_end],
        X.iloc[split:],
        y.iloc[:train_end],
        y.iloc[split:],
        {
            "split_index": split,
            "train_end_index": train_end,
            "purge_gap": purge_gap,
            "purged_indices": list(X.index[train_end:split]),
        },
    )


def train_final_model(
    X: pd.DataFrame,
    y: pd.Series,
    train_pct: float = 0.8,
    use_stacking: bool = False,
    horizon: int = 1,
) -> tuple[object, dict]:
    """
    Train the final model on a purged chronological prefix; evaluate on the held-out suffix.

    The forward-label horizon is removed between train and test so the final
    holdout follows the same no-overlap rule as walk-forward evaluation.

    use_stacking=True builds the full XGB+RF+ET+GBM+LGBM stacking ensemble
    (accurate but slow — 10-30 min on 50-year data). Default is a calibrated
    XGBoost pipeline which trains in ~30 seconds and achieves comparable
    accuracy on large datasets.
    """
    import xgboost as xgb

    CalibratedClassifierCV = importlib.import_module("sklearn.calibration").CalibratedClassifierCV
    metrics = importlib.import_module("sklearn.metrics")
    accuracy_score = metrics.accuracy_score
    classification_report = metrics.classification_report
    confusion_matrix = metrics.confusion_matrix
    f1_score = metrics.f1_score
    roc_auc_score = metrics.roc_auc_score
    Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
    StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

    X_train, X_test, y_train, y_test, split_meta = _purged_holdout_split(
        X,
        y,
        train_pct=train_pct,
        horizon=horizon,
    )

    if use_stacking:
        logger.info("Training stacking ensemble on %d samples...", len(X_train))
        model = build_stacking_ensemble()
    else:
        logger.info("Training calibrated XGBoost on %d samples...", len(X_train))
        base = xgb.XGBClassifier(
            n_estimators=_N_EST or 500,
            max_depth=3 if _CI else 6,
            learning_rate=0.1 if _CI else 0.03,
            subsample=0.80,
            colsample_bytree=0.80,
            min_child_weight=3,
            gamma=0.05,
            reg_alpha=0.1,
            reg_lambda=1.5,
            scale_pos_weight=float(np.nan_to_num((y_train == 0).sum(), nan=1.0))
            / max(float(np.nan_to_num((y_train == 1).sum(), nan=0.0)), 1),
            eval_metric="logloss",
            random_state=42,
            n_jobs=1,
        )
        cal = CalibratedClassifierCV(base, method="isotonic", cv=_CV)
        model = Pipeline([("scaler", StandardScaler()), ("model", cal)])

    model.fit(X_train, y_train)

    preds = model.predict(X_test)
    proba = model.predict_proba(X_test)[:, 1]

    acc = accuracy_score(y_test, preds)
    f1 = f1_score(y_test, preds, zero_division=0)
    try:
        auc = roc_auc_score(y_test, proba)
    except ValueError:
        auc = 0.5

    logger.info("Final model  acc=%.3f  f1=%.3f  auc=%.3f", acc, f1, auc)
    logger.info("\n%s", classification_report(y_test, preds))
    logger.info("Confusion matrix:\n%s", confusion_matrix(y_test, preds))

    # Save final model — always written as stacking_ensemble.pkl regardless of
    # whether the full stacker or calibrated XGBoost was used, so downstream
    # loaders (ml/__init__.py) have a stable path.
    model_path = MODEL_DIR / "stacking_ensemble.pkl"
    from ml.feature_set import stamp_feature_set_version

    stamp_feature_set_version(model)
    joblib.dump(model, model_path)
    logger.info("Saved final model → %s", model_path)

    # Save the scaler separately so live inference can normalise features
    # without loading the full pipeline (faster cold-start).
    try:
        scaler = model.named_steps["scaler"]
        scaler_path = MODEL_DIR / "feature_scaler.pkl"
        joblib.dump(scaler, scaler_path)
        logger.info("Saved feature scaler → %s", scaler_path)
    except Exception as exc:
        logger.warning("Could not extract scaler from pipeline: %s", exc)

    return model, {
        "train_size": len(X_train),
        "test_size": len(X_test),
        **base_rate_baselines(y_test, preds),  # A0 fix #8
        "accuracy": round(acc, 4),
        "f1": round(f1, 4),
        "auc": round(auc, 4),
        "feature_count": X.shape[1],
        "features": list(X.columns),
        "purge_gap": split_meta["purge_gap"],
        "purged_rows": len(split_meta["purged_indices"]),
        "split_index": split_meta["split_index"],
    }


# ─────────────────────────────────────────────────────────────────────────────
# Feature importance
# ─────────────────────────────────────────────────────────────────────────────


def extract_feature_importance(model, feature_names: list[str]) -> dict:
    """
    Extract feature importance from the pipeline.

    Handles two pipeline shapes:
      1. Calibrated stacking ensemble  → Pipeline → CalibratedCV → StackingClassifier → XGB
      2. Calibrated plain XGBoost      → Pipeline → CalibratedCV → XGBClassifier
    Falls back to an empty dict if neither path succeeds (importance is
    informational only — training is not affected).
    """
    try:
        cal_model = model.named_steps["model"]
        inner = cal_model.calibrated_classifiers_[0].estimator

        # Path 1: stacking ensemble — extract XGB base learner
        if hasattr(inner, "estimators_"):
            xgb_model = dict(inner.estimators_).get("xgb")
            if xgb_model and hasattr(xgb_model, "feature_importances_"):
                imp = pd.Series(xgb_model.feature_importances_, index=feature_names)
                return {k: round(float(v), 6) for k, v in imp.nlargest(20).items()}

        # Path 2: plain XGBoost wrapped in CalibratedClassifierCV
        if hasattr(inner, "feature_importances_"):
            imp = pd.Series(inner.feature_importances_, index=feature_names)
            return {k: round(float(v), 6) for k, v in imp.nlargest(20).items()}
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)
    return {}


def archive_artifact_before_overwrite(path: Path, registry: Any | None = None) -> Path | None:
    """Preserve the artifact about to be overwritten, and repoint its registry entries.

    This is the mechanism that produced the registry corruption repaired by
    ``repair_model_registry.py --resync``, rather than the damage it caused.

    This module writes ``advanced_oos.pkl`` with ``joblib.dump`` and never
    touches the registry — a grep for "registry" here returns nothing. So each
    retrain replaces the bytes that existing entries describe, in place and
    silently. Four entries ended up pointing at one file with two different
    recorded accuracies because three of them described a model that no longer
    existed at that path. ``MODEL_IDENTITY.md`` says the same in prose:
    retraining in place *"left every older registry entry pointing at the new
    file while still describing the model it replaced."*

    Repairing the manifest without fixing this means the next retrain
    reproduces it.

    So before the overwrite, the current artifact is copied to a
    content-addressed name — ``advanced_oos.<sha12>.pkl`` — and every registry
    entry whose recorded ``sha256`` matches those bytes is repointed at the
    copy. Each entry then describes a file that still exists and still contains
    what the entry says it does.

    The sidecar travels with it, for provenance rather than for the audit.
    ``audit_manifest`` resolves ``<stem>_meta.json`` from the *artifact's own*
    stem, so an archived ``advanced_oos.<sha12>.pkl`` looks for
    ``advanced_oos.<sha12>_meta.json`` and simply finds nothing if it was not
    archived — it does not fall back to the new model's metadata, and a missing
    sidecar is explicitly not treated as a mismatch.

    The cost of dropping it is quieter and worse: the archived bytes would have
    no record of what they measured, so the accuracy on the registry entry
    could never again be checked against anything. That is precisely the
    situation ``--resync`` had to guess its way out of.

    Scope, stated plainly: archives match ``ml/saved_models/*.pkl`` in
    ``.gitignore`` and are deliberately **not** committed — a copy of every
    historical model would bloat the repository. They are runtime state on the
    machine that trained. After a fresh clone the repointed entries will be
    reported by ``audit_manifest`` as ``missing_artifacts``, and can be cleared
    with ``repair_model_registry.py --prune-missing``.

    That is the intended trade. An entry naming a file that is honestly absent
    is a reportable finding; an entry naming a file that exists and contains a
    different model is a silent lie, and is what this codebase actually had.

    Returns the archive path, or ``None`` when there was nothing to preserve
    (the first training run). Never raises: failing to update the manifest must
    not abort a training run, and must not lose the archived bytes either.
    """
    path = Path(path)
    if not path.exists():
        return None

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    archive = path.with_name(f"{path.stem}.{digest[:12]}{path.suffix}")

    # Content-addressed, so re-archiving identical bytes is a no-op rather than
    # a second copy.
    if not archive.exists():
        shutil.copy2(path, archive)
        logger.info("Archived previous artifact %s → %s", path.name, archive.name)

    sidecar = path.with_name(f"{path.stem}_meta.json")
    archived_sidecar = archive.with_name(f"{archive.stem}_meta.json")
    if sidecar.exists() and not archived_sidecar.exists():
        shutil.copy2(sidecar, archived_sidecar)
        logger.info("Archived sidecar %s → %s", sidecar.name, archived_sidecar.name)

    if registry is None:
        return archive

    try:
        manifest = registry._load()
        versions = manifest.get("versions", {})
        repointed = []
        for name, entry in versions.items():
            # Match on the digest, not the filename: the entry's own record of
            # which bytes it describes is the authority. An entry pointing at
            # this path with a *different* digest was already inconsistent and
            # is not this function's to rewrite.
            if entry.get("sha256") == digest:
                entry["file"] = str(archive)
                repointed.append(name)

        if repointed:
            registry._save(manifest)
            logger.info(
                "Repointed %d registry entr(y/ies) at the archived artifact so they still describe "
                "the bytes they were registered with: %s",
                len(repointed),
                repointed,
            )
    except Exception as exc:
        # The bytes are already safe on disk; a manifest problem must not abort
        # training or undo the archive.
        logger.warning(
            "Could not repoint registry entries at %s (%s). The archived artifact is intact; "
            "run scripts/repair_model_registry.py to reconcile the manifest.",
            archive.name,
            exc,
        )

    return archive


def _archival_registry():
    """The registry whose entries describe the artifacts in ``MODEL_DIR``.

    ``archive_artifact_before_overwrite`` rewrites registry entries by digest.
    When ``--model-dir`` redirects a run, the shipped registry must not be
    touched — a rehearsal output that happened to hold the served model's
    bytes would otherwise repoint ``ml/saved_models/registry.json`` at a
    temporary directory. So a redirected run archives against its own
    ``registry.json``; only the packaged directory uses the singleton.
    """
    try:
        from ml.model_registry import ModelRegistry, get_registry

        packaged = (ROOT / "ml" / "saved_models").resolve()
        if Path(MODEL_DIR).resolve() != packaged:
            return ModelRegistry(Path(MODEL_DIR) / "registry.json")
        return get_registry()
    except Exception as _reg_exc:
        logger.debug("registry unavailable for archival: %s", _reg_exc)
        return None


def write_feature_stats(X: pd.DataFrame, path: Path | None = None) -> dict[str, dict[str, float]]:
    """Write the per-feature training distribution the drift guard compares against.

    ``ml/saved_models/feature_stats.json`` had four readers — the inference
    engine's drift guard, ``DriftMonitor.from_feature_stats``, the model-card
    endpoint, and two retrain workflows that list it as a build output — and no
    writer anywhere in the codebase. ``InferenceEngine._load_train_stats``'s
    docstring even named this module as the producer. The file never existed, so
    ``drift_guard_active()`` was False in every deployment and drift went
    unmonitored for the life of the project. The workflows' ``git add ... ||
    true`` swallowed the missing path on every run.

    Format is fixed by the reader::

        {"feature_name": {"mean": float, "std": float}, ...}

    Two classes of column are deliberately omitted rather than written, because
    both produce a guard that runs and can never fire correctly:

    * **No finite values.** A NaN mean makes every z-score NaN, and
      ``NaN > threshold`` is False, so the feature is silently exempt while
      appearing covered.
    * **Zero variance.** The guard divides by ``max(train_std, 1e-9)``, so a
      constant feature yields either z=0 or z≈1e9 — never a meaningful signal,
      and the latter would pin the guard to permanent drift.

    Omitting them lets the coverage check in ``_check_feature_drift`` see the
    real picture instead of counting dead columns as monitored.

    Std is the population standard deviation (``ddof=0``): the guard compares a
    live window mean against the training distribution itself, not against a
    sample estimate of a wider one.
    """
    path = Path(path) if path is not None else MODEL_DIR / "feature_stats.json"

    stats: dict[str, dict[str, float]] = {}
    skipped_nonfinite: list[str] = []
    skipped_constant: list[str] = []

    for col in X.columns:
        series = pd.to_numeric(X[col], errors="coerce")
        finite = series[np.isfinite(series)]
        if finite.empty:
            skipped_nonfinite.append(str(col))
            continue

        mean = float(finite.mean())
        std = float(finite.std(ddof=0))
        if not np.isfinite(mean) or not np.isfinite(std) or std <= 0.0:
            skipped_constant.append(str(col))
            continue

        stats[str(col)] = {"mean": mean, "std": std}

    path.parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, sort_keys=True)

    logger.info("Saved drift-guard feature stats (%d features) → %s", len(stats), path)
    if skipped_nonfinite:
        logger.warning(
            "feature_stats: %d column(s) had no finite values and are NOT monitored for drift: %s",
            len(skipped_nonfinite),
            skipped_nonfinite[:10],
        )
    if skipped_constant:
        logger.warning(
            "feature_stats: %d constant column(s) are NOT monitored for drift: %s",
            len(skipped_constant),
            skipped_constant[:10],
        )
    return stats


def write_feature_importances(importance: dict, path: Path | None = None) -> None:
    """Persist feature importances, the other artifact the workflows claim to produce.

    ``retrain.yml`` and ``quarterly_retrain.yml`` both upload and commit
    ``ml/saved_models/feature_importances.json``. Like ``feature_stats.json`` it
    was never written by anything; ``extract_feature_importance`` computed the
    values, logged the top ten, and dropped them into the training report only.
    """
    path = Path(path) if path is not None else MODEL_DIR / "feature_importances.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8") as f:
        json.dump(importance or {}, f, indent=2, sort_keys=True)
    logger.info("Saved feature importances (%d features) → %s", len(importance or {}), path)


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────


def _sharpe_se(n_trades: int, sr_est: float = 1.52) -> float | None:
    """
    Standard error of the Sharpe ratio estimate, or **None when it cannot be measured**.

    For i.i.d. returns: SE(SR) ≈ sqrt((1 + 0.5*SR²) / T).
    At SR=1.52 and T=48:  SE ≈ 0.21 — NOT robust.
    At SR=1.52 and T=600: SE ≈ 0.06 — credible.

    This is a lower bound — real returns have autocorrelation and fat tails
    which inflate the true SE further.

    Gate: require N >= 600 trades before treating Sharpe as a credible metric.

    **N < 2 returns None, not `float("inf")`.** With fewer than two trades the SE
    does not exist, and this dict is served over HTTP: `json.dumps` rejects
    infinity, so an `inf` here answers **500** on `POST /api/broker/stamp-oanda`
    (found live 2026-10-14 — the paper clock's `clock.status()` carries this
    snapshot) and writes `Infinity`, which is not JSON, into
    `multi_symbol_report.json`. `None` is also what the rest of the platform
    already means by unmeasured: `core/live_trading_gate.py` reads a missing SE
    as *"trade count or Sharpe SE unmeasured"* and **blocks**, which is the
    correct direction for an unknown number.
    """
    if n_trades < 2:
        return None
    return float(np.sqrt(max((1 + 0.5 * float(np.nan_to_num(sr_est, nan=0.0)) ** 2) / max(n_trades, 1), 0.0)))


def sharpe_gate_check(n_trades: int, sharpe: float = 1.52, target_n: int = 600) -> dict:
    """
    Check whether the Sharpe ratio is statistically credible.

    Returns a dict with:
      - se: current standard error
      - credible: True when SE <= 0.10 (requires ~N=600 at SR=1.52)
      - n_required: trades needed for SE <= 0.10
      - gate_passed: True when n_trades >= target_n and SE <= 0.10
      - message: human-readable summary
    """
    se = _sharpe_se(n_trades, sr_est=sharpe)
    # Solve for N where SE = 0.10: N = (1 + 0.5*SR²) / 0.01
    n_required = int(np.ceil((1 + 0.5 * sharpe**2) / 0.01))
    # An unmeasured SE is not a small SE: `se <= 0.10` on None used to be a
    # TypeError, and the `inf` it replaced evaluated False by luck. Say it.
    credible = se is not None and se <= 0.10
    gate_passed = n_trades >= target_n and credible
    se_text = f"{se:.3f}" if se is not None else "unmeasured"

    if gate_passed and credible:
        msg = f"Sharpe gate PASSED: N={n_trades} >= {target_n}, SE={se_text} <= 0.10"
    else:
        msg = (
            f"Sharpe gate BLOCKED: N={n_trades} trades, SE={se_text}. "
            f"Need N>={target_n} (SE<=0.10 requires N>={n_required}). "
            f"Run multi-symbol backtest targeting N=600 trades."
        )
    return {
        "n_trades": n_trades,
        "sharpe": sharpe,
        "se": round(se, 4) if se is not None else None,
        "credible": credible,
        "gate_passed": gate_passed,
        "target_n": target_n,
        "n_required_for_se_010": n_required,
        "message": msg,
    }


class SharpeProgressTracker:
    """
    Tracks live Sharpe ratio progress toward the N=600 credibility gate.

    Records per-trade returns and computes a rolling Sharpe ratio with its
    standard error.  Emits a structured status dict on every update so the
    caller can log progress, gate live trading, or surface metrics to a
    dashboard.

    Usage::

        tracker = SharpeProgressTracker(target_n=600, target_sharpe=1.5)
        for pnl in trade_pnls:
            status = tracker.update(pnl)
            if status["gate_passed"]:
                enable_live_trading()

    Parameters
    ----------
    target_n      : Trade count required for a credible Sharpe (default 600).
    target_sharpe : Minimum Sharpe ratio required for live trading (default 1.5).
    annualise     : Annualisation factor — 252 for daily, 8736 for hourly
                    (default 252).
    """

    def __init__(
        self,
        target_n: int = 600,
        target_sharpe: float = 1.5,
        annualise: int = 252,
    ) -> None:
        if target_n < 2:
            raise ValueError("target_n must be >= 2")
        if annualise <= 0:
            raise ValueError("annualise must be > 0")
        self._target_n = target_n
        self._target_sharpe = target_sharpe
        self._annualise = annualise
        self._returns: list[float] = []

    # ── Core update ───────────────────────────────────────────────────────────

    def update(self, trade_return: float) -> dict:
        """
        Record one trade return and return the current status dict.

        Parameters
        ----------
        trade_return : Fractional P&L for the trade (e.g. 0.012 = +1.2%).

        Returns
        -------
        dict with keys:
          n_trades, sharpe, sharpe_se, annualised_return, annualised_vol,
          gate_passed, credible, target_n, target_sharpe, pct_to_gate,
          message
        """
        self._returns.append(float(trade_return))
        return self.status()

    # ── Status snapshot ───────────────────────────────────────────────────────

    def status(self) -> dict:
        """Return the current progress snapshot without recording a new trade."""
        n = len(self._returns)
        if n < 2:
            return {
                "n_trades": n,
                "sharpe": 0.0,
                # Unmeasured, and this snapshot is served: an `inf` here is a 500.
                "sharpe_se": None,
                "annualised_return": 0.0,
                "annualised_vol": 0.0,
                "gate_passed": False,
                "credible": False,
                "target_n": self._target_n,
                "target_sharpe": self._target_sharpe,
                "pct_to_gate": round(n / self._target_n * 100, 1),
                "message": f"Insufficient trades: {n} < 2 (need {self._target_n})",
            }

        arr = np.array(self._returns, dtype=np.float64)
        mean_r = float(arr.mean())
        std_r = float(arr.std(ddof=1))

        ann_return = mean_r * self._annualise
        ann_vol = float(np.nan_to_num(std_r, nan=0.0)) * np.sqrt(max(self._annualise, 1e-9))
        sharpe = (ann_return / ann_vol) if ann_vol > 1e-12 else 0.0
        se = _sharpe_se(n, sr_est=sharpe if sharpe > 0 else 1.52)

        gate_passed = bool(n >= self._target_n and sharpe >= self._target_sharpe)
        credible = bool(se <= 0.10)  # type: ignore[operator]

        pct = round(min(n / self._target_n * 100, 100.0), 1)

        if gate_passed:
            msg = f"Gate PASSED: N={n}, Sharpe={sharpe:.3f} >= {self._target_sharpe}, SE={se:.3f}"
        elif n < self._target_n:
            msg = f"Progress: {n}/{self._target_n} trades ({pct}%), Sharpe={sharpe:.3f}, SE={se:.3f}"
        else:
            msg = f"N={n} reached but Sharpe={sharpe:.3f} < {self._target_sharpe} — gate blocked"

        return {
            "n_trades": n,
            "sharpe": round(sharpe, 4),
            "sharpe_se": round(se, 4) if se is not None else None,
            "annualised_return": round(ann_return, 4),
            "annualised_vol": round(ann_vol, 4),
            "gate_passed": gate_passed,
            "credible": credible,
            "target_n": self._target_n,
            "target_sharpe": self._target_sharpe,
            "pct_to_gate": pct,
            "message": msg,
        }

    # ── Convenience helpers ───────────────────────────────────────────────────

    def reset(self) -> None:
        """Clear all recorded returns."""
        self._returns.clear()

    @property
    def n_trades(self) -> int:
        """Number of trades recorded so far."""
        return len(self._returns)

    @property
    def is_gate_passed(self) -> bool:
        """True when both the trade-count and Sharpe targets are met."""
        return self.status()["gate_passed"]

    def to_dict(self) -> dict:
        """Alias for status() — for serialisation compatibility."""
        return self.status()


def oos_eval_advanced(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_oos: pd.DataFrame,
    y_oos: pd.Series,
    block_len: int | None = None,
    instrument: str | None = None,
) -> dict:
    """
    Train the production model on X_train/y_train; evaluate on held-out X_oos/y_oos.

    Uses a calibrated XGBoost pipeline (not the full stacker) so the OOS run
    completes in reasonable time on large datasets.  The full stacker is trained
    separately in train_final_model().

    Returns accuracy, F1, AUC, and a one-sided binomial p-value testing
    H0: accuracy <= 0.5.

    That p-value is NOT evidence of skill: on a window that is 65% up,
    always-up passes it (A0, D5). The skill measurements are the ``oos_*``
    keys from :func:`ml.oos_skill.oos_skill_metrics` -- accuracy of the
    always-majority predictor on this same window, balanced accuracy, and a
    moving-block bootstrap 95% CI on AUC (``block_len`` rows per block,
    default the 5-bar label horizon). They are written into
    ``advanced_oos_meta.json`` and the returned dict, and
    ``ModelRegistry.promote`` refuses a model whose accuracy is not above that
    baseline or whose AUC lower bound is not above 0.5.

    Statistical significance
    ------------------------
    The credible performance number is OOS accuracy (p-value from binomial test),
    not Sharpe ratio.  N=45 trades gives Sharpe SE ≈ ±0.54 — not statistically
    robust.  Need ~250 trades for SE ≤ ±0.3.
    """
    import xgboost as xgb
    from scipy.stats import binomtest

    CalibratedClassifierCV = importlib.import_module("sklearn.calibration").CalibratedClassifierCV
    metrics = importlib.import_module("sklearn.metrics")
    accuracy_score = metrics.accuracy_score
    classification_report = metrics.classification_report
    f1_score = metrics.f1_score
    roc_auc_score = metrics.roc_auc_score
    Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
    StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

    base = xgb.XGBClassifier(
        n_estimators=_N_EST or 600,
        max_depth=3 if _CI else 5,
        learning_rate=0.1 if _CI else 0.025,
        subsample=0.75,
        colsample_bytree=0.75,
        min_child_weight=3,
        gamma=0.05,
        reg_alpha=0.1,
        reg_lambda=1.5,
        scale_pos_weight=float(np.nan_to_num((y_train == 0).sum(), nan=1.0))
        / max(float(np.nan_to_num((y_train == 1).sum(), nan=0.0)), 1),
        eval_metric="logloss",
        random_state=42,
        n_jobs=1,
    )
    cal = CalibratedClassifierCV(base, method="isotonic", cv=_CV)
    model = Pipeline([("scaler", StandardScaler()), ("model", cal)])
    model.fit(X_train, y_train)

    preds = model.predict(X_oos)
    proba = model.predict_proba(X_oos)[:, 1]
    acc = accuracy_score(y_oos, preds)
    f1 = f1_score(y_oos, preds, zero_division=0)
    try:
        auc = roc_auc_score(y_oos, proba)
    except ValueError:
        auc = 0.5

    n = len(y_oos)
    # Exact count of correct predictions. round(acc * n) can be off-by-one due
    # to float error, and this binomial p-value gates production deployment.
    k = int(np.sum(np.asarray(preds) == np.asarray(y_oos)))
    binom_result = binomtest(k, n, p=0.5, alternative="greater")
    p_value = float(binom_result.pvalue)

    # Skill against the base rate of THIS window (A0 fix #1). Measured on the
    # same predictions and labels as acc/auc above, so the baseline and the
    # accuracy describe one window. Recorded at oos_accuracy's precision.
    from ml.oos_skill import DEFAULT_BLOCK_LEN, oos_skill_metrics

    skill = oos_skill_metrics(
        np.asarray(y_oos, dtype=int),
        np.asarray(proba, dtype=float),
        preds=np.asarray(preds, dtype=int),
        block_len=block_len or DEFAULT_BLOCK_LEN,
    )
    skill_fields = {k: v for k, v in skill.items() if k not in ("oos_n", "oos_accuracy", "oos_auc")}
    logger.info(
        "OOS vs base rate  acc=%.4f  always-majority=%.4f  balanced=%s  AUC 95%% CI=[%s, %s]",
        skill["oos_accuracy"],
        skill["oos_majority_baseline_accuracy"],
        skill["oos_balanced_accuracy"],
        skill["oos_auc_ci_low"],
        skill["oos_auc_ci_high"],
    )

    # Accuracy SE: sqrt(p*(1-p)/n) — 95% CI half-width
    acc_se = float(np.sqrt(max(float(np.nan_to_num(acc * (1 - acc), nan=0.0)) / max(n, 1), 0.0)))

    logger.info(
        "OOS advanced  acc=%.3f±%.3f  f1=%.3f  auc=%.3f  n=%d  k=%d  p=%.4f  significant=%s",
        acc,
        acc_se,
        f1,
        auc,
        n,
        k,
        p_value,
        p_value < 0.05,
    )
    logger.info("\n%s", classification_report(y_oos, preds))

    # Determine OOS date range
    oos_start = X_oos.index[0].date() if hasattr(X_oos.index[0], "date") else str(X_oos.index[0])
    oos_end = X_oos.index[-1].date() if hasattr(X_oos.index[-1], "date") else str(X_oos.index[-1])

    # Save OOS model with metadata sidecar.
    #
    # Preserve whatever is already at this path first. Overwriting it in place
    # is what left older registry entries describing a model that no longer
    # existed there — the defect repaired by repair_model_registry.py --resync.
    out_path = MODEL_DIR / "advanced_oos.pkl"
    archive_artifact_before_overwrite(out_path, registry=_archival_registry())

    # Bind the feature-definition version to the bytes, so the live scorer can
    # refuse this artifact if the definitions later change (A0 fix #5).
    from ml.feature_set import FEATURE_SET_VERSION, stamp_feature_set_version

    stamp_feature_set_version(model)
    joblib.dump(model, out_path)
    logger.info("Saved OOS model → %s", out_path)

    # A classification holdout measures accuracy over bars, not executions.
    # Without trade entries/exits and realised PnL, neither trade count nor
    # trade-level Sharpe/SE can be inferred from this evaluation.
    sharpe_gate = {
        "status": "unmeasured",
        "gate_passed": False,
        "credible": False,
        "target_n": 600,
        "message": (
            "Sharpe gate BLOCKED: unmeasured OOS trade outcomes. "
            "Run a trade-level backtest with realised returns and verify "
            "both N>=600 trades and SE<=0.10 before live deployment."
        ),
    }
    logger.info("Sharpe gate: %s", sharpe_gate["message"])

    # Write a lightweight metadata file alongside the model so loaders can
    # verify accuracy without unpickling the full pipeline.
    meta = {
        "model_file": "advanced_oos.pkl",
        "model_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "trained_at": datetime.now(UTC).isoformat(),
        "symbol": instrument,
        # ci_mode=True means the model was trained with HOPEFX_CI=1 (n_estimators=20,
        # fast CI build).  The live deployment gate in api/trading.py reads this field
        # and blocks live orders until a full production retrain is done with HOPEFX_CI=0.
        "ci_mode": _CI,
        "oos_accuracy": round(acc, 4),
        "oos_accuracy_se": round(acc_se, 4),
        "oos_f1": round(f1, 4),
        "oos_auc": round(auc, 4),
        "oos_p_value": round(p_value, 4),
        "oos_significant": bool(p_value < 0.05),
        "oos_n": n,
        "oos_period": f"{oos_start} → {oos_end}",
        **skill_fields,
        "train_size": len(X_train),
        "feature_count": X_train.shape[1],
        "feature_set_version": FEATURE_SET_VERSION,
        "sharpe_gate": sharpe_gate,
        "sharpe_note": f"N={n} OOS classification bars; {sharpe_gate['message']}",
        # The measured held-out distribution. ml/drift_detector loads exactly
        # this key as the reference; without it the model reports
        # `reference_insufficient` no matter how many OOS bars were scored.
        # `proba` is already computed above for the AUC, so this records a
        # measurement that was already made rather than a new estimate.
        "oos_probabilities": [round(float(v), 6) for v in np.asarray(proba, dtype=float)],
        "n_reference": int(len(proba)),
        "reference_kind": "held_out_oos",
    }
    # ── Calibration, measured on the held-out set ────────────────────────────
    #
    # `proba` above is the model's predicted probability on X_oos, and `y_oos`
    # is what actually happened — the only data in this function that can
    # answer "when it says 70%, does it happen 70% of the time?".
    #
    # ml/inference_engine.py used to score calibration as `1.0 if a calibrator
    # pickle loaded else 0.0` and said in its own docstring that nothing in
    # training recorded a real number. This is that number. A badly-fitted
    # calibrator used to clear any MIN_CALIBRATION threshold; now it cannot.
    #
    # Written to its own file rather than only into `meta`, because the
    # inference engine must read it without depending on the shape of the
    # training metadata, and because a run that could not measure must leave
    # NO file — an absent report is unmeasured, and ModelQualityGate fails
    # closed on that. Writing a placeholder would recreate the defect.
    from ml.calibration_metrics import calibration_report as _calibration_report

    _cal = _calibration_report(np.asarray(proba, dtype=float), np.asarray(y_oos, dtype=float))
    cal_path = MODEL_DIR / "calibration_report.json"
    if _cal is None:
        meta["calibration"] = None
        logger.warning(
            "Calibration NOT measured on the OOS set (n=%d, needs >=100 and both classes). "
            "No calibration_report.json written — the quality gate will treat the model as "
            "unmeasured rather than passed.",
            n,
        )
        Path(cal_path).unlink(missing_ok=True)
    else:
        meta["calibration"] = _cal.as_dict()
        with Path(cal_path).open("w", encoding="utf-8") as f:
            json.dump(_cal.as_dict(), f, indent=2, sort_keys=True)
        logger.info(
            "Calibration on OOS: ECE=%.4f Brier=%.4f score=%.4f (n=%d) → %s",
            _cal.ece,
            _cal.brier,
            _cal.calibration_score,
            _cal.n_samples,
            cal_path,
        )

    meta_path = MODEL_DIR / "advanced_oos_meta.json"
    with Path(meta_path).open("w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    logger.info("Saved OOS metadata → %s", meta_path)

    return {
        "train_size": len(X_train),
        "oos_size": n,
        "correct_predictions": k,
        "accuracy": round(acc, 4),
        "accuracy_se": round(acc_se, 4),
        "f1": round(f1, 4),
        "auc": round(auc, 4),
        "p_value_binomial": round(p_value, 4),
        "significant": bool(p_value < 0.05),
        "oos_period": f"{oos_start} → {oos_end}",
        "symbol": instrument,
        "test": "one-sided binomial (H0: accuracy <= 0.5)",
        "feature_set_version": FEATURE_SET_VERSION,
        # The keys the promotion gate reads, under the names it reads them.
        "oos_accuracy": round(acc, 4),
        **skill_fields,
        "sharpe_gate": sharpe_gate,
        "sharpe_note": sharpe_gate["message"],
    }


#: The OOS window may take at most this share of the labelled rows.
OOS_MAX_FRACTION = 0.40
#: Fewer OOS rows than this gives accuracy SE > ~0.05; no window is used.
OOS_MIN_ROWS = 100


def split_oos_by_date(
    X: pd.DataFrame,
    y: pd.Series,
    oos_years: float,
    horizon: int,
    max_fraction: float = OOS_MAX_FRACTION,
    min_rows: int = OOS_MIN_ROWS,
) -> dict[str, Any]:
    """Hold out every row dated after ``last_date - oos_years`` (A0 fix #7, D6).

    ``--oos-years`` used to become ``oos_years * 252`` ROWS of the feature
    frame. The filtered target drops ~9% of bars, so "8 years" covered 9.6.
    The window is now defined by date, anchored on the last labelled row.

    When the dated window holds more than ``max_fraction`` of the rows it is
    shortened to that share — logged at WARNING and returned as
    ``capped=True`` with the dates actually covered, never silently. Fewer than
    ``min_rows`` OOS rows means no OOS window (``X_oos is None``).

    The last ``horizon`` training rows are purged: their forward-return labels
    reach into the OOS window.
    """
    empty = {
        "X_cv": X,
        "y_cv": y,
        "X_oos": None,
        "y_oos": None,
        "oos_years_requested": float(oos_years),
        "oos_start": None,
        "oos_end": None,
        "oos_calendar_years": 0.0,
        "capped": False,
    }
    if oos_years <= 0 or len(X) == 0:
        return empty
    if (
        not isinstance(X.index, pd.DatetimeIndex)
        or not X.index.is_monotonic_increasing
        or X.index.has_duplicates
        or not X.index.equals(y.index)
    ):
        raise ValueError("OOS split requires aligned, unique, increasing, non-null timestamp indices")
    last = pd.Timestamp(X.index[-1])
    cutoff = last - pd.Timedelta(days=round(float(oos_years) * 365.25))
    if not X.index.notna().all():
        raise ValueError("OOS split cannot compare missing timestamps to the cutoff")
    n_oos = int((X.index > cutoff).sum())
    capped = False
    cap = int(len(X) * max_fraction)
    if n_oos > cap:
        logger.warning(
            "--oos-years %.2f covers %d of %d rows (> %.0f%%); shortening the OOS window to the last %d rows. "
            "The report records the dates actually held out.",
            oos_years,
            n_oos,
            len(X),
            max_fraction * 100,
            cap,
        )
        n_oos, capped = cap, True
    if n_oos < min_rows:
        logger.warning(
            "--oos-years %.2f gives only %d OOS rows (need >= %d) — no OOS window", oos_years, n_oos, min_rows
        )
        return empty

    X_cv, y_cv = X.iloc[:-n_oos], y.iloc[:-n_oos]
    X_oos, y_oos = X.iloc[-n_oos:], y.iloc[-n_oos:]
    purge = max(int(horizon), 0)
    if purge > 0 and len(X_cv) > purge:
        X_cv, y_cv = X_cv.iloc[:-purge], y_cv.iloc[:-purge]
    start, end = pd.Timestamp(X_oos.index[0]), pd.Timestamp(X_oos.index[-1])
    # Calendar span the window covers: from the day after the last bar before it.
    prev = pd.Timestamp(X.index[-n_oos - 1]) if len(X) > n_oos else start
    return {
        "X_cv": X_cv,
        "y_cv": y_cv,
        "X_oos": X_oos,
        "y_oos": y_oos,
        "oos_years_requested": float(oos_years),
        "oos_start": str(start.date()),
        "oos_end": str(end.date()),
        "oos_calendar_years": round((end - prev).days / 365.25, 3),
        "capped": capped,
    }


def _git_commit() -> str:
    """Best-effort current revision; a constant fallback never breaks a run."""
    import subprocess

    try:
        return subprocess.run(  # nosec B603 B607 - fixed argv, no shell
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()
    except Exception:
        return "0000000"


def record_training_run(
    *,
    report: Mapping[str, Any],
    X: pd.DataFrame,
    y: pd.Series,
    args: Any,
    report_path: Path,
    store: Any | None = None,
    git_commit: str | None = None,
) -> str | None:
    """Append-only record of this retrain in ``ml.experiment_tracker``.

    Never registers, promotes or activates anything, and never consults
    ``promotion_eligible`` -- it only gives ``ml.validation.trials``'s
    deflated Sharpe ratio an honest count of how many configurations were
    actually searched. Failures here are logged and swallowed: a tracker
    outage must never fail the training run it is reporting on.
    """
    try:
        from ml.experiment_tracker import DatasetRef, ExperimentStore

        tracker = store if store is not None else ExperimentStore()
        dataset_digest = hashlib.sha256(
            pd.util.hash_pandas_object(X, index=True).values.tobytes()
            + pd.util.hash_pandas_object(pd.Series(y), index=True).values.tobytes()
        ).hexdigest()
        run_id = tracker.start_run(
            author="train_advanced",
            git_commit=git_commit or _git_commit(),
            entrypoint="ml.train_advanced:main",
            datasets=[DatasetRef(f"{getattr(args, 'symbol', 'unknown')}_advanced_training", dataset_digest)],
            feature_set_id=str(getattr(X, "attrs", {}).get("feature_set_version") or "advanced_features:v1"),
            hyperparameters={
                "years": getattr(args, "years", None),
                "oos_years": getattr(args, "oos_years", None),
                "horizon": getattr(args, "horizon", None),
                "stacking": bool(getattr(args, "stacking", False)),
                "symbol": getattr(args, "symbol", None),
            },
            seed=0,
        )
        metrics: dict[str, float] = {}
        final_acc = report.get("final", {}).get("accuracy")
        if isinstance(final_acc, (int, float)) and math_isfinite(final_acc):
            metrics["final_accuracy"] = float(final_acc)
        oos_acc = report.get("oos", {}).get("accuracy")
        if isinstance(oos_acc, (int, float)) and math_isfinite(oos_acc):
            metrics["oos_accuracy"] = float(oos_acc)
        artifacts = [report_path] if Path(report_path).is_file() else []
        tracker.finish_run(run_id, metrics=metrics, artifact_paths=artifacts)
        return run_id
    except Exception as exc:  # recording must never break a training run
        logger.warning("experiment-tracker recording skipped: %s", exc)
        return None


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        description="Train advanced XAUUSD stacking ensemble",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python ml/train_advanced.py --years 50 --oos-years 8   # production run\n"
            "  python ml/train_advanced.py --years 50 --oos-years 8 --stacking  # full ensemble\n"
            "  python ml/train_advanced.py --years 8  --no-macro      # quick smoke-test\n"
        ),
    )
    parser.add_argument(
        "--years",
        type=int,
        default=50,
        help="Years of history to download (default: 50)",
    )
    parser.add_argument(
        "--symbol",
        default="GC=F",
        help=(
            "Training-instrument provenance recorded in model metadata. It is also "
            "the Yahoo ticker only when download fallback is used. Keep GC=F for "
            "the bundled futures-derived history; use XAUUSD only with verified spot data."
        ),
    )
    parser.add_argument(
        "--no-macro",
        action="store_true",
        help="Skip macro features (DXY, VIX, yields, SPX)",
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=1,
        help="Prediction horizon in bars (default: 1)",
    )
    parser.add_argument(
        "--splits",
        type=int,
        default=8,
        help="Walk-forward CV splits (default: 8)",
    )
    parser.add_argument(
        "--min-move",
        type=float,
        default=0.25,
        help="Min ATR move for filtered target (default: 0.25)",
    )
    parser.add_argument(
        "--no-filter",
        action="store_true",
        help="Disable filtered target (train on all bars)",
    )
    parser.add_argument(
        "--stacking",
        action="store_true",
        help="Use full stacking ensemble for final model (slow; default: calibrated XGBoost)",
    )
    parser.add_argument(
        "--oos-years",
        type=float,
        default=8.0,
        help=(
            "Reserve the last N CALENDAR years (every row dated after last_date - N years) "
            "as a completely held-out OOS period, capped at 40%% of rows (the cap is logged "
            "and recorded). The model is trained on all data before this window and "
            "evaluated on it against the window's own base rate. "
            "Default: 8.0 (8-year held-out OOS on the ~26-year default dataset, "
            "data/XAUUSD_40Y.csv, is ~31%% of data). "
            "Set to 0 to disable OOS and use walk-forward CV only."
        ),
    )
    parser.add_argument(
        "--use-cached",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Load OHLCV from the bundled long-history CSV (data/XAUUSD_40Y.csv) — the "
            "default, broker-free data source. Pass --no-use-cached to force a Yahoo download."
        ),
    )
    parser.add_argument(
        "--cached-csv",
        type=str,
        default=None,
        help=(
            "Path to cached OHLCV CSV (used with --use-cached). When given, it is the only file "
            "tried. Default: data/XAUUSD_40Y.csv. data/XAUUSD_50Y.csv is never selected "
            "automatically; named explicitly it still passes through the plausibility gate, "
            "which refuses its contaminated windows."
        ),
    )
    parser.add_argument(
        "--no-download",
        action="store_true",
        help=(
            "Refuse the Yahoo Finance fallback when the cache yields nothing (GC=F is futures, "
            "not XAUUSD spot). scripts/retrain_horizon5.py always passes this."
        ),
    )
    parser.add_argument(
        "--model-dir",
        type=str,
        default=None,
        help=(
            "Write every artifact here instead of ml/saved_models, so a rehearsal cannot touch "
            "the committed models. Deliberately NOT read from ML_MODEL_DIR, which deployments "
            "already set for other purposes (docs/HARDENING_BACKLOG.md)."
        ),
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help=(
            "Smoke-test mode: 2 years, no OOS, no macro, 2 CV splits. "
            "Completes in ~30 s. For CI and quick sanity checks."
        ),
    )
    args = parser.parse_args(argv)

    if args.model_dir:
        global MODEL_DIR
        MODEL_DIR = Path(args.model_dir)
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        logger.info("Model output directory: %s", MODEL_DIR)

    # ── Smoke-test overrides ──────────────────────────────────────────────────
    if args.smoke:
        # This used to force --oos-years to 0.0 unconditionally, discarding
        # whatever the caller passed. scripts/retrain_horizon5.py computes
        # oos_years=1.0 for its own --smoke path specifically so the CI smoke
        # run produces a real OOS split (see its own docstring) and passes it
        # explicitly on the command line — but this block silently overwrote
        # it back to 0 every time. With oos_years=0, split_oos_by_date()
        # always returns X_oos=None, so oos_eval_advanced() — the ONLY
        # function that writes advanced_oos.pkl, advanced_oos_meta.json and
        # calibration_report.json — was never called. The smoke CI step could
        # then only ever "pass" by finding a committed artifact from an
        # earlier, unrelated run, never one this run produced.
        # docs/ai/MASTER_OUTSTANDING.md §A0 · --id RETRAIN-SMOKE-NO-OOS.
        logger.info(
            "Smoke-test mode: overriding --years 2 --no-macro --splits 2 (--oos-years left as given: %s)",
            args.oos_years,
        )
        args.years = 2
        args.no_macro = True
        args.splits = 2
        args.use_cached = True  # prefer cache in smoke mode

    # Use extended 200+ feature builder when available, fall back to base
    try:
        from ml.features_extended import build_extended_features as _build_fn

        logger.info("Using extended 200+ feature builder (features_extended.py)")
    except ImportError:
        from ml.advanced_features import build_advanced_features as _build_fn

        logger.info("Using base 100-feature builder (features_extended.py not found)")

    # ── Fetch data ────────────────────────────────────────────────────────────
    ohlcv = fetch_gold_ohlcv(
        args.symbol,
        args.years,
        use_cached=getattr(args, "use_cached", False),
        cached_csv=getattr(args, "cached_csv", None),
        allow_download=not args.no_download,
    )
    end_dt = datetime.now(UTC)
    start_dt = end_dt - timedelta(days=args.years * 365)

    macro_df = None
    if not args.no_macro:
        macro_df = fetch_macro(start_dt, end_dt)

    # ── Build features ────────────────────────────────────────────────────────
    logger.info(
        "Building advanced feature matrix (macro=%s, filtered=%s)...",
        macro_df is not None,
        not args.no_filter,
    )

    X, y = _build_fn(
        ohlcv,
        macro_df=macro_df,
        horizon=args.horizon,
        use_filtered_target=not args.no_filter,
        min_move_atr=args.min_move,
    )
    logger.info("Feature matrix: %d rows × %d columns", *X.shape)
    logger.info("Class balance: %s", y.value_counts().to_dict())

    if len(X) < 100:
        logger.error("Too few samples (%d) after filtering — reduce --min-move", len(X))
        sys.exit(1)

    # ── OOS split (if requested) ──────────────────────────────────────────────
    # Carve the OOS period off the END of the dataset before any model training.
    # This is the only valid way to estimate live performance — the OOS set is
    # never seen during training or hyperparameter selection.
    # The window is defined by DATE (A0 fix #7): every row after
    # last_date - oos_years, with the horizon purged from the end of training.
    split = split_oos_by_date(X, y, args.oos_years, horizon=args.horizon)
    X_cv, y_cv, X_oos, y_oos = split["X_cv"], split["y_cv"], split["X_oos"], split["y_oos"]
    oos_n = 0 if X_oos is None else len(X_oos)
    if X_oos is not None:
        logger.info(
            "OOS split: train/CV=%d rows, OOS=%d rows, %s → %s (%.2f calendar years; requested %.2f%s)",
            len(X_cv),
            oos_n,
            split["oos_start"],
            split["oos_end"],
            split["oos_calendar_years"],
            args.oos_years,
            ", CAPPED at 40% of rows" if split["capped"] else "",
        )

    # ── Walk-forward evaluation (on CV portion only) ──────────────────────────
    logger.info(
        "\n=== Walk-forward CV (XGBoost + calibration, %d folds) ===",
        args.splits,
    )
    wf = walk_forward_eval(X_cv, y_cv, n_splits=args.splits, horizon=args.horizon)

    logger.info(
        "Walk-forward  acc=%.3f±%.3f  f1=%.3f  auc=%.3f  p=%.4f  significant=%s",
        wf.get("mean_accuracy", 0),
        wf.get("std_accuracy", 0),
        wf.get("mean_f1", 0),
        wf.get("mean_auc", 0),
        wf.get("p_value", 1),
        wf.get("significant", False),
    )

    # ── Train final model (on CV portion) ────────────────────────────────────
    mode = "stacking ensemble" if args.stacking else "calibrated XGBoost"
    logger.info("\n=== Training final model (%s) ===", mode)
    final_model, final_metrics = train_final_model(
        X_cv,
        y_cv,
        use_stacking=args.stacking,
    )

    # Feature importance
    importance = extract_feature_importance(final_model, list(X_cv.columns))
    if importance:
        logger.info("Top features: %s", list(importance.keys())[:10])
    write_feature_importances(importance)

    # The drift guard's only input. Computed from the CV training matrix —
    # the distribution the final model was actually fitted on, which is what
    # live feature means must be compared against. Without this file
    # InferenceEngine.drift_guard_active() is False and drift is undetected.
    write_feature_stats(X_cv)

    # ── Held-out OOS evaluation ───────────────────────────────────────────────
    oos_metrics: dict[str, Any] = {}
    if X_oos is not None:
        logger.info("\n=== Held-out OOS evaluation (%d bars) ===", oos_n)
        oos_metrics = oos_eval_advanced(
            X_cv,
            y_cv,
            X_oos,
            y_oos,
            instrument=args.symbol,
        )

    # ── Save report ───────────────────────────────────────────────────────────
    report = {
        "symbol": args.symbol,
        "years": args.years,
        "oos_years": args.oos_years,
        "macro_features": macro_df is not None,
        "filtered_target": not args.no_filter,
        "min_move_atr": args.min_move,
        "horizon": args.horizon,
        "sample_count": len(X),
        "cv_sample_count": len(X_cv),
        "oos_sample_count": oos_n,
        "oos_start": split["oos_start"],
        "oos_end": split["oos_end"],
        "oos_calendar_years": split["oos_calendar_years"],
        "oos_window_capped": split["capped"],
        "feature_count": X.shape[1],
        "feature_set_version": X.attrs.get("feature_set_version"),
        "trained_at": datetime.now(UTC).isoformat(),
        "walkforward": wf,
        "final": final_metrics,
        "oos": oos_metrics,
        "top_features": importance,
    }

    report_path = MODEL_DIR / "advanced_training_report.json"
    with Path(report_path).open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    logger.info("Report saved → %s", report_path)
    record_training_run(report=report, X=X, y=y, args=args, report_path=report_path)

    # ── Summary ───────────────────────────────────────────────────────────────
    logger.info("\n" + "=" * 65)
    logger.info("ADVANCED TRAINING SUMMARY")
    logger.info("=" * 65)
    logger.info("  Symbol          : %s  (%s years)", args.symbol, args.years)
    logger.info("  Samples (total) : %s  (after filtered-target)", len(X))
    logger.info("  CV samples      : %s", len(X_cv))
    logger.info(
        "  OOS samples     : %s  (%s → %s, %.2f calendar years held out; requested %.2f)",
        oos_n,
        split["oos_start"],
        split["oos_end"],
        split["oos_calendar_years"],
        args.oos_years,
    )
    logger.info("  Features        : %s", X.shape[1])
    logger.info("  Macro features  : %s", macro_df is not None)
    logger.info("")
    logger.info(
        f"  Walk-forward accuracy : {wf.get('mean_accuracy', 0):.3f} ± {wf.get('std_accuracy', 0):.3f}",
    )
    logger.info(
        "  Walk-forward baselines: balanced=%s  always-majority=%s  folds beating majority=%s/%s",
        wf.get("mean_balanced_accuracy"),
        wf.get("mean_majority_baseline_accuracy"),
        wf.get("folds_beating_majority"),
        len(wf.get("folds", [])),
    )
    logger.info("  Walk-forward F1       : %.3f", wf.get("mean_f1", 0))
    logger.info("  Walk-forward AUC      : %.3f", wf.get("mean_auc", 0))
    logger.info(
        f"  p-value (vs random)   : {wf.get('p_value', 1):.4f}  "
        f"{'✓ significant' if wf.get('significant') else '✗ not significant'}",
    )
    logger.info("")
    logger.info("  Final holdout accuracy: %.3f", final_metrics["accuracy"])
    logger.info(
        "  Final holdout baselines: balanced=%s  always-majority=%s",
        final_metrics.get("balanced_accuracy"),
        final_metrics.get("majority_baseline_accuracy"),
    )
    logger.info("  Final holdout F1      : %.3f", final_metrics["f1"])
    logger.info("  Final holdout AUC     : %.3f", final_metrics["auc"])

    if oos_metrics:
        logger.info("")
        sig = "✓ significant" if oos_metrics.get("significant") else "✗ not significant"
        oos_period = oos_metrics.get("oos_period", "n/a")
        acc_se = oos_metrics.get("accuracy_se", 0)
        logger.info("  OOS period            : %s", oos_period)
        logger.info(
            f"  OOS accuracy          : {oos_metrics['accuracy']:.3f} ± {acc_se:.3f}  (n={oos_metrics['oos_size']})",
        )
        logger.info(
            "  OOS baselines         : balanced=%s  always-majority=%s  always-up=%s  always-down=%s",
            oos_metrics.get("oos_balanced_accuracy"),
            oos_metrics.get("oos_majority_baseline_accuracy"),
            oos_metrics.get("oos_always_up_accuracy"),
            oos_metrics.get("oos_always_down_accuracy"),
        )
        if oos_metrics.get("oos_prior_shift_flagged"):
            logger.warning(
                "  OOS PRIOR SHIFT: model predicts up on %s of bars, the window is up on %s — accuracy mostly "
                "measures that gap, not skill.",
                oos_metrics.get("oos_predicted_up_rate"),
                oos_metrics.get("oos_base_rate"),
            )
        # Is this a classifier at all? Accuracy and AUC are computed correctly from
        # a degenerate prediction vector and therefore cannot detect one — that is
        # how sixty configurations were rejected as "no edge in the data" while the
        # object in front of them emitted a single class. See
        # docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md.
        #
        # This is now BLOCKING, not a warning. The earlier version logged
        # "DEGENERATE" and then printed accuracy, AUC and a binomial p-value for an
        # object that emitted one class — so the very run that should have been
        # discarded produced the most confident-looking output in the sweep. A
        # diagnostic that does not stop the thing it diagnoses is decoration.
        #
        # `record_degenerate` keeps the run in the results as a recorded
        # non-result rather than a crash: the sweep exists to explore, and "this
        # configuration cannot classify" is a finding. What must not happen is that
        # it gets scored as if it were a model.
        _health = None
        try:
            from ml.prediction_health import check_probabilities

            _health = check_probabilities(oos_metrics.get("oos_probabilities") or [])
        except Exception as _health_exc:  # never let the diagnostic break a run
            logger.debug("prediction-health check skipped: %s", _health_exc)

        if _health is not None and _health.n and not _health.healthy:
            logger.error(
                "  Prediction health     : DEGENERATE — %s\n"
                "  REFUSING to report this configuration's metrics as a model result. "
                "An object that emits one class scores the base rate by construction, "
                "so its accuracy, AUC and p-value describe the target's prior and not "
                "the model.",
                _health.summary(),
            )
            oos_metrics["degenerate"] = True
            oos_metrics["promotion_eligible"] = False
            oos_metrics["promotion_blockers"] = [f"degenerate prediction distribution: {_health.summary()}"]
            # Deliberately NOT raising and NOT returning early: this block lives in
            # `main()`, so a bare `return` would abort the rest of the CLI run —
            # including the summaries and the exit status — over one bad
            # configuration. The metrics below are skipped instead.
            _skip_metric_report = True
        else:
            _skip_metric_report = False
            if _health is not None and _health.n:
                logger.info("  Prediction health     : OK — %s", _health.summary())

        if not _skip_metric_report:
            logger.info("  OOS F1                : %.3f", oos_metrics["f1"])
            logger.info("  OOS AUC               : %.3f", oos_metrics["auc"])
            logger.info("  OOS p-value (binomial): %.4f  %s", oos_metrics["p_value_binomial"], sig)
            logger.info("")
        # Sharpe SE gate — always shown when OOS is run
        sg = oos_metrics.get("sharpe_gate", {})
        gate_status = "PASSED ✓" if sg.get("gate_passed") else "BLOCKED ✗"
        logger.info("  ─── Sharpe SE Gate ────────────────────────────────────────")
        logger.info(
            "  N=%s OOS classification bars | Trades=%s | SE=%s | Gate: %s",
            oos_metrics["oos_size"],
            sg.get("n_trades", "unmeasured"),
            sg.get("se", "unmeasured"),
            gate_status,
        )
        logger.info("  Need N>=%s for SE<=0.10 (credible Sharpe).", sg.get("target_n", 600))
        logger.info("  N_required for SE<=0.10: %s", sg.get("n_required_for_se_010", "?"))
        logger.info("  Run multi-symbol backtest (XAU+BTC+ETH) targeting N=600.")
        logger.info("  Credible metric: OOS accuracy (binomial p-value above).")
        logger.info("  Do NOT commit live capital until 30+ days paper trading done.")
        logger.info("  ────────────────────────────────────────────────────────────")

    logger.info("")
    # Evaluate against the OOS target rather than the in-sample target. (The
    # "68% validated" this comment cited is the leakage-contaminated figure; the
    # clean measurement is ~0.534 against a 0.5578 baseline.)
    oos_acc = oos_metrics.get("accuracy", 0) if oos_metrics else 0
    final_acc = final_metrics["accuracy"]
    if oos_acc >= 0.68:
        logger.info("  ✓ OOS TARGET MET: %s >= 68.0%% (validated production threshold)", f"{oos_acc:.1%}")
    elif oos_acc >= 0.55:
        logger.warning("  ⚠ OOS above chance (%s) but below 68%% production threshold", f"{oos_acc:.1%}")
    elif oos_acc > 0:
        logger.info("  ✗ OOS below target (%s) — check feature quality and data volume", f"{oos_acc:.1%}")
    elif final_acc >= 0.85:
        logger.info("  ✓ In-sample target met (no OOS run — use --oos-years 8 for validation)")
    elif final_acc >= 0.70:
        logger.warning("  ⚠ Partial in-sample accuracy — run with --oos-years 8 to validate")
    else:
        logger.info("  ✗ Below target — check feature quality and data volume")

    logger.info("=" * 65)

    return report


def retrain_advanced_predictor(
    years: int = 50,
    oos_years: int = 4,
    stacking: bool = True,
) -> dict:
    """Programmatic retrain entry point for the advanced_oos model.

    ``TrainingManager._dispatch_training`` imported this name and it did not
    exist, so every advanced_oos retrain job raised ImportError into the job
    handler and was recorded as failed. The module only ever had the argparse
    ``main()``.

    Defaults mirror the production retrain documented in AGENTS.md
    (``--years 50 --oos-years 4 --stacking``). Returns ``main()``'s report dict,
    which is what the caller stores as the job's metrics.

    This is a full retrain: expect 10-60 minutes depending on hardware. The
    caller already runs it on a worker thread.
    """
    argv = ["--years", str(years), "--oos-years", str(oos_years)]
    if stacking:
        argv.append("--stacking")
    return main(argv)


if __name__ == "__main__":
    main()


# ── AdvancedTrainer: object-oriented wrapper around the module-level functions ─

from dataclasses import dataclass as _dc
from typing import Any as _Any


@_dc
class AdvancedTrainerConfig:
    """Configuration for AdvancedTrainer."""

    oos_years: int = 3
    min_years: int = 5
    model_dir: str = "ml/saved_models"
    feature_importance: bool = True
    sharpe_gate: bool = True
    horizon: int = 1  # forward-return label horizon; drives CV purge gap


class AdvancedTrainer:
    """
    Object-oriented wrapper around the module-level advanced training pipeline.

    Provides a stable import surface for external callers:
        from ml.train_advanced import AdvancedTrainer
        trainer = AdvancedTrainer()
        report = trainer.train(df)

    Internally delegates to walk_forward_eval / train_final_model / oos_eval_advanced.
    """

    def __init__(self, config: AdvancedTrainerConfig | None = None) -> None:
        self.config = config or AdvancedTrainerConfig()
        self._report: dict[str, _Any] = {}
        self._tracker: SharpeProgressTracker | None = None

    # ── public API ────────────────────────────────────────────────────────────

    def train(self, df: pd.DataFrame) -> dict[str, _Any]:
        """
        Run the full advanced training pipeline on *df* and return the report.

        Steps
        -----
        1. Build features and target from the raw OHLCV DataFrame.
        2. Split into in-sample and OOS sets based on oos_years.
        3. Walk-forward cross-validation on the in-sample set.
        4. Final model training on the full in-sample set.
        5. OOS evaluation on the held-out set.
        6. Sharpe gate check.
        """
        from ml.advanced_features import build_advanced_features

        # 1. Build X, y from raw OHLCV. The feature builder returns the matrix
        # and label separately; it does not add a "target" column to X.
        _horizon = max(int(self.config.horizon), 1)
        X_all, y_all = build_advanced_features(df, horizon=_horizon)

        # 2. Split in-sample / OOS by DATE (A0 fix #7), same rule as the CLI.
        min_n = round(self.config.min_years * 252)
        if len(X_all) < min_n:
            raise ValueError(
                f"DataFrame has {len(X_all)} rows after feature engineering; "
                f"need at least {min_n} ({self.config.min_years} years)."
            )

        split = split_oos_by_date(X_all, y_all, float(self.config.oos_years), horizon=_horizon)
        if split["X_oos"] is not None:
            X_cv, y_cv, X_oos, y_oos = split["X_cv"], split["y_cv"], split["X_oos"], split["y_oos"]
        else:
            X_cv, X_oos = X_all, X_all.iloc[0:0]
            y_cv, y_oos = y_all, y_all.iloc[0:0]

        # 3. Walk-forward cross-validation (gap purges the label horizon)
        wf = walk_forward_eval(X_cv, y_cv, horizon=_horizon)

        # 4. Final model on full in-sample data
        import os as _os

        _os.makedirs(self.config.model_dir, exist_ok=True)
        final = train_final_model(X_cv, y_cv, horizon=_horizon)

        # 5. OOS evaluation (skip if no OOS data)
        if len(X_oos) > 0:
            oos = oos_eval_advanced(X_cv, y_cv, X_oos, y_oos)
        else:
            oos = {"n_trades": 0, "sharpe": 0.0, "skipped": "no OOS data"}

        self._report = {
            "walk_forward": wf,
            "final_model": final,
            "oos_eval": oos,
        }

        if self.config.sharpe_gate:
            n_trades = oos.get("n_trades", 0)
            sharpe = oos.get("sharpe", 0.0)
            gate = sharpe_gate_check(n_trades=n_trades, sharpe=sharpe)
            self._report["sharpe_gate"] = gate

        return self._report

    def get_tracker(self) -> SharpeProgressTracker:
        """Return a SharpeProgressTracker initialised from the last training run."""
        if self._tracker is None:
            self._tracker = SharpeProgressTracker()
        return self._tracker

    @property
    def report(self) -> dict[str, _Any]:
        """Last training report (empty dict if train() not yet called)."""
        return self._report
