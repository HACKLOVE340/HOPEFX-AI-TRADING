#!/usr/bin/env python3
# Copyright (c) 2025-2026
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/train_with_macro.py
======================
Train XAUUSD direction models with macro features (DXY, VIX, yields, SPX).

Walk-forward validation on up to 50 years of daily data.
Reports accuracy, F1, Sharpe, and statistical significance (binomial test).

Statistical significance notes
-------------------------------
  N=45 trades is insufficient for Sharpe significance (SE ≈ ±0.54).
  Need ~250 trades for SE ≤ ±0.3.
  The credible performance number is OOS accuracy (p-value from binomial test),
  not Sharpe ratio.  Do not commit live capital until 30+ days paper trading done.

Data availability note
----------------------
Yahoo Finance (yfinance) provides GC=F (Gold Futures) daily data back to
approximately 1974 (~50 years). Requesting --years 50 will fetch all
available history; yfinance silently clips to the earliest available date
so the actual bar count may be less than 50 × 252 trading days.

For tick-level or intraday data beyond what Yahoo provides, supplement
with a commercial data vendor (e.g. Refinitiv, Bloomberg, Quandl/Nasdaq)
and pass the pre-downloaded CSV via --csv-path.

Usage
-----
    # Full 50-year daily history (recommended for production)
    python ml/train_with_macro.py --years 50

    # Quick smoke test
    python ml/train_with_macro.py --years 5 --no-macro

    # Custom symbol / horizon
    python ml/train_with_macro.py --years 50 --symbol GC=F --horizon 1

Output
------
    ml/saved_models/xgb_macro.pkl
    ml/saved_models/rf_macro.pkl
    ml/saved_models/training_report.json
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import os
import sys
import warnings
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from typing import Any

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# ── Paths ─────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
MODEL_DIR = ROOT / "ml" / "saved_models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)


def fetch_gold_ohlcv(symbol: str, years: int) -> pd.DataFrame:
    """Download XAUUSD/GC=F daily OHLCV from Yahoo Finance.

    Yahoo Finance provides GC=F data back to approximately 1974 (~50 years).
    Requesting more years than available is safe — yfinance clips silently to
    the earliest available date. The actual bar count is logged after download.
    """
    yf = importlib.import_module("yfinance")

    end = datetime.now(UTC)
    start = end - timedelta(days=years * 365)
    logger.info(
        "Requesting %d years of %s daily data (%s → %s)",
        years,
        symbol,
        start.date(),
        end.date(),
    )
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
    raw.columns = [c.lower() if isinstance(c, str) else c[0].lower() for c in raw.columns]
    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    # Refuse-by-default training gate (shared with ml/train_advanced.py): bar
    # integrity with drop_bad_rows=False, then the spike / flat-bar checks.
    from ml.train_advanced import _assert_price_history_is_plausible

    _assert_price_history_is_plausible(raw, f"yahoo:{symbol}")
    actual_years = (raw.index[-1] - raw.index[0]).days / 365.25
    logger.info(
        "Downloaded %d bars for %s (%.1f years: %s → %s)",
        len(raw),
        symbol,
        actual_years,
        raw.index[0].date(),
        raw.index[-1].date(),
    )
    return raw


def load_gold_ohlcv_from_csv(path: str, resample: str = "1D") -> pd.DataFrame:
    """Load gold OHLCV from a local CSV instead of Yahoo Finance.

    The download path needs egress to Yahoo, which a sandbox (and any
    air-gapped deployment) does not have. A verified dataset on disk is
    also a better provenance story than a live fetch: the file has a
    checksum, a date range and a licence, and the run is reproducible.

    Accepts the two header shapes the public datasets use:
      ``datetime,open,high,low,close,volume``  (getdata-finance, ISO-8601 UTC)
      ``date,open,high,low,close,volume``      (Dukascopy daily)

    Sub-daily input is resampled here so a 1-minute file is usable as the
    daily series this trainer expects. Resampling upward loses nothing —
    the OHLC aggregate of a day's minutes IS that day's bar.

    The same refuse-by-default integrity gate the Yahoo path uses runs on
    the result: a CSV that is one flat bar repeated, or carries an
    implausible spike, is rejected exactly as a bad download would be.
    """
    import pandas as pd

    # Broker exports are semicolon-separated often enough that sniffing the
    # delimiter is worth it: pandas' single-char default would read the whole
    # line as one column and the failure would surface as "no datetime column",
    # which points at the wrong thing.
    with open(path, encoding="utf-8-sig") as handle:
        head = handle.readline()
    delimiter = ";" if head.count(";") > head.count(",") else ","

    frame = pd.read_csv(path, sep=delimiter)
    frame.columns = [str(c).strip().lower() for c in frame.columns]

    time_col = next(
        (c for c in ("datetime", "date", "time", "timestamp", "datetime_utc")
         if c in frame.columns),
        None,
    )
    if time_col is None:
        raise ValueError(
            f"{path}: no datetime column (looked for datetime/date/time/timestamp); "
            f"found {list(frame.columns)}"
        )
    # Some authoritative series are a single official fix per day rather than
    # a traded bar: the LBMA gold PM fix is one price, and the whole published
    # history is close-only. Rejecting it for want of an ``open`` column would
    # discard the best-licensed long gold series there is.
    #
    # A close-only series is accepted and the other three columns are set
    # equal to the fix. That is honest here and only here: with one observation
    # per day, open == high == low == close IS what was measured, so the
    # intrabar range features come out as a flat zero instead of as a number
    # invented from noise. The `close_only` flag is passed to the integrity
    # gate so it can tell this representation from a manufactured gap-fill.
    alias = {"gold_pm_usd": "close", "value": "close", "price": "close"}
    frame = frame.rename(columns={k: v for k, v in alias.items() if k in frame.columns})
    if "close" not in frame.columns:
        raise ValueError(f"{path}: no close (or gold_pm_usd/value/price) column")

    # Measured BEFORE any column is filled in: the flag describes what the
    # source published, so it must be read off the file as received.
    close_only = not {"open", "high", "low"}.issubset(frame.columns)
    if close_only:
        for col in ("open", "high", "low"):
            if col not in frame.columns:
                frame[col] = frame["close"]
        logger.info(
            "%s: close-only series; open/high/low set to the daily fix "
            "(flat bars, not traded ranges)",
            path,
        )

    # Two timestamp shapes appear in the public datasets this loader accepts:
    # ISO-8601 (``2026-03-26T02:28:00+00:00``) and dotted broker export
    # (``2004.06.11 00:00``). A bare epoch-millisecond column also turns up.
    raw_time = frame[time_col]
    if pd.api.types.is_numeric_dtype(raw_time):
        frame[time_col] = pd.to_datetime(raw_time, unit="ms", utc=True)
    else:
        text = raw_time.astype(str).str.strip()
        if text.str.match(r"^\d{4}\.\d{2}\.\d{2}").any():
            text = text.str.replace(".", "-", regex=False).str.replace(
                r"^(\d{4})-(\d{2})-(\d{2})", r"\1-\2-\3", regex=True
            )
        frame[time_col] = pd.to_datetime(text, utc=True, format="mixed")
    frame = frame.set_index(time_col).sort_index()
    if frame.index.has_duplicates:
        before = len(frame)
        frame = frame[~frame.index.duplicated(keep="last")]
        logger.warning("%s: dropped %d duplicate timestamps", path, before - len(frame))

    if "volume" not in frame.columns:
        frame["volume"] = 0.0

    frame = frame[["open", "high", "low", "close", "volume"]].astype(float)
    if (frame["close"] <= 0).any():
        dropped = int((frame["close"] <= 0).sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
        frame = frame[frame["close"] > 0]
        logger.warning("%s: dropped %d bars with non-positive close", path, dropped)

    if resample:
        rule = resample.strip().upper()
        # Detect intraday from the TYPICAL gap between bars, not the total
        # span: six months of 1-minute bars spans six months and would pass
        # a span-based check while still being 179,662 rows the daily
        # trainer cannot use. The median gap is what distinguishes the two.
        if len(frame) > 1:
            median_gap_s = float(
                pd.Series(frame.index).diff().dt.total_seconds().median()
            )
        else:
            median_gap_s = 86400.0
        intraday = median_gap_s < 86400 * 0.9
        if intraday and rule in {"1D", "D"}:
            frame = frame.resample("1D").agg(
                {"open": "first", "high": "max", "low": "min",
                 "close": "last", "volume": "sum"}
            ).dropna(how="any")
            logger.info("%s: resampled intraday to daily, %d bars", path, len(frame))

    frame.index = pd.to_datetime(frame.index).tz_localize(None)

    from ml.train_advanced import _assert_price_history_is_plausible

    _assert_price_history_is_plausible(
        frame, f"csv:{path}", close_only_source=close_only
    )
    logger.info(
        "Loaded %d bars from %s (%s → %s)",
        len(frame),
        path,
        frame.index[0].date(),
        frame.index[-1].date(),
    )
    return frame


def fetch_macro(start: datetime, end: datetime) -> pd.DataFrame | None:
    """Fetch macro data (DXY, VIX, yields, SPX)."""
    try:
        from ml.macro_features import fetch_macro_history

        df = fetch_macro_history(start, end, interval="1d")
        if df.empty:
            logger.warning("Macro data fetch returned empty DataFrame")
            return None
        logger.info(
            "Fetched macro data: %d rows, columns=%s",
            len(df),
            list(df.columns),
        )
        return df
    except Exception as exc:
        logger.warning("Macro fetch failed: %s", exc)
        return None


def build_features(
    ohlcv: pd.DataFrame,
    macro_df: pd.DataFrame | None,
    prediction_horizon: int = 1,
) -> tuple[pd.DataFrame, pd.Series]:
    """Build feature matrix and binary direction target."""
    # ml/training/ directory shadows ml/training.py — import directly from the file
    import importlib.util as _ilu

    _spec = _ilu.spec_from_file_location(
        "ml._training_module",
        Path(__file__).parent / "training.py",
    )
    _mod = _ilu.module_from_spec(_spec)  # type: ignore[arg-type]
    _spec.loader.exec_module(_mod)  # type: ignore[union-attr]
    FeatureEngineer = _mod.FeatureEngineer
    fe = FeatureEngineer(
        include_indicators=True,
        include_lags=True,
        include_macro=True,
        include_regime=True,
        macro_df=macro_df,
    )
    X, y_class, _y_reg, _ = fe.create_features(
        ohlcv,
        target_col="close",
        prediction_horizon=prediction_horizon,
        lookback_window=20,
    )
    return X, y_class


def _compute_fold_sharpe(
    X_test: pd.DataFrame,
    y_test: pd.Series,
    preds: np.ndarray,
    annualise: bool = True,
) -> float:
    """
    Compute annualised Sharpe ratio for a single walk-forward fold.

    Strategy: go long (+1) when pred=1, short (-1) when pred=0.
    Realised return proxy: next-bar close return × signal direction.

    The 'returns' or 'log_returns' column in X_test is used as the
    next-bar return proxy (it is the 1-bar lagged return, so it represents
    the return that was realised on the bar being predicted).

    This is a 1-bar holding period with no transaction costs — an upper
    bound on strategy performance, not a live trading estimate.

    Returns 0.0 if the return series cannot be reconstructed.
    """
    # Prefer log_returns (more stationary), fall back to returns
    ret_col = None
    for candidate in ("log_returns", "returns", "returns_lag_1", "log_ret_lag_1"):
        if candidate in X_test.columns:
            ret_col = candidate
            break

    if ret_col is None:
        return 0.0

    bar_returns = X_test[ret_col].values
    # Signal: +1 for long (pred=1), -1 for short (pred=0)
    signal = np.where(preds == 1, 1.0, -1.0)
    strategy_returns = signal * bar_returns

    if len(strategy_returns) < 2:
        return 0.0

    mu = np.mean(strategy_returns)
    std = np.std(strategy_returns, ddof=1)
    # A flat series has no Sharpe. This used to test `std == 0.0`, an exact
    # comparison against a computed float: np.std([0.01] * 30, ddof=1) is
    # 1.76e-18, so the guard fell through and the `max(std, 1e-9)` below
    # divided by 1e-9, reporting the +/-10 clip ceiling for a series with no
    # variation. It held for exactly representable values (0.25, 1.0, 0.0) and
    # failed for 0.01 and 0.1 — the magnitudes daily returns actually take.
    # 1e-12 sits well above float noise and well below the 1e-9 floor used next.
    if not np.isfinite(std) or std < 1e-12:
        return 0.0

    sharpe = float(np.nan_to_num(mu, nan=0.0)) / max(float(np.nan_to_num(std, nan=0.0)), 1e-9)
    if annualise:
        sharpe *= np.sqrt(252)  # daily bars → annualised
    return float(np.clip(sharpe, -10.0, 10.0))


def walk_forward_eval(
    X: pd.DataFrame,
    y: pd.Series,
    n_splits: int = 5,
    model_type: str = "xgb",
) -> dict:
    """
    Walk-forward cross-validation.

    Returns dict with per-fold metrics and aggregate statistics.
    """
    import xgboost as xgb

    RandomForestClassifier = importlib.import_module("sklearn.ensemble").RandomForestClassifier
    metrics = importlib.import_module("sklearn.metrics")
    accuracy_score, f1_score = metrics.accuracy_score, metrics.f1_score
    TimeSeriesSplit = importlib.import_module("sklearn.model_selection").TimeSeriesSplit

    tscv = TimeSeriesSplit(n_splits=n_splits)
    fold_results = []

    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

        _n_neg = float(np.nan_to_num((y_train == 0).sum(), nan=1.0))
        _n_pos = float(np.nan_to_num((y_train == 1).sum(), nan=0.0))
        _spw = _n_neg / max(_n_pos, 1.0)
        if model_type == "xgb":
            model = xgb.XGBClassifier(
                n_estimators=300,
                max_depth=4,
                learning_rate=0.05,
                subsample=0.8,
                colsample_bytree=0.8,
                min_child_weight=5,
                gamma=0.1,
                reg_alpha=0.1,
                reg_lambda=1.0,
                scale_pos_weight=_spw,
                eval_metric="logloss",
                random_state=42,
                n_jobs=-1,
            )
        else:
            model = RandomForestClassifier(
                n_estimators=300,
                max_depth=6,
                min_samples_leaf=10,
                max_features="sqrt",
                class_weight="balanced",
                random_state=42,
                n_jobs=-1,
            )

        model.fit(X_train, y_train)
        preds = model.predict(X_test)
        # ``predict_proba`` returns one column when the training fold holds a
        # single class, so indexing ``[:, 1]`` raises IndexError and the whole
        # walk-forward dies on a fold that simply had nothing to learn. That
        # degenerate case is worth seeing in the fold metrics, not worth
        # crashing over.
        _proba = preds
        if hasattr(model, "predict_proba"):
            _p = model.predict_proba(X_test)
            _proba = _p[:, 1] if _p.ndim == 2 and _p.shape[1] > 1 else _p[:, 0]

        acc = accuracy_score(y_test, preds)
        f1 = f1_score(y_test, preds, zero_division=0)

        # ── Sharpe ratio from simulated long/short strategy ───────────────────
        # Signal: +1 (long) when pred=1, -1 (short) when pred=0.
        # Realised P&L proxy: next-bar close return × signal direction.
        # This is a 1-bar holding period with no transaction costs — an upper
        # bound on strategy performance, not a live trading estimate.
        # Annualised Sharpe = mean(daily_ret) / std(daily_ret) × sqrt(252).
        sharpe = _compute_fold_sharpe(X_test, y_test, preds)

        fold_results.append(
            {
                "fold": fold + 1,
                "train_size": len(train_idx),
                "test_size": len(test_idx),
                "accuracy": round(acc, 4),
                "f1": round(f1, 4),
                "sharpe": round(sharpe, 4),
            },
        )
        logger.info(
            "Fold %d/%d  acc=%.3f  f1=%.3f  sharpe=%.3f  train=%d  test=%d",
            fold + 1,
            n_splits,
            acc,
            f1,
            sharpe,
            len(train_idx),
            len(test_idx),
        )

    accs = [r["accuracy"] for r in fold_results]
    f1s = [r["f1"] for r in fold_results]
    sharpes = [r["sharpe"] for r in fold_results]

    # One-sample t-test: H0 = mean accuracy == 0.5 (random)
    t_stat, p_value = stats.ttest_1samp(accs, 0.5)

    return {
        "model": model_type,
        "folds": fold_results,
        "mean_accuracy": round(float(np.mean(accs)), 4),
        "std_accuracy": round(float(np.std(accs)), 4),
        "mean_f1": round(float(np.mean(f1s)), 4),
        "mean_sharpe": round(float(np.mean(sharpes)), 4),
        "t_stat": round(float(t_stat), 4),
        "p_value": round(float(p_value), 4),
        "significant": bool(p_value < 0.05),
    }


def train_final_model(
    X: pd.DataFrame,
    y: pd.Series,
    model_type: str = "xgb",
    train_pct: float = 0.8,
):
    """Train on 80% of data, evaluate on held-out 20%."""
    joblib = importlib.import_module("joblib")
    import xgboost as xgb

    RandomForestClassifier = importlib.import_module("sklearn.ensemble").RandomForestClassifier
    metrics = importlib.import_module("sklearn.metrics")
    accuracy_score = metrics.accuracy_score
    classification_report = metrics.classification_report
    f1_score = metrics.f1_score

    split = int(len(X) * train_pct)
    X_train, X_test = X.iloc[:split], X.iloc[split:]
    y_train, y_test = y.iloc[:split], y.iloc[split:]

    _n_neg2 = float(np.nan_to_num((y_train == 0).sum(), nan=1.0))
    _n_pos2 = float(np.nan_to_num((y_train == 1).sum(), nan=0.0))
    _spw2 = _n_neg2 / max(_n_pos2, 1.0)
    if model_type == "xgb":
        model = xgb.XGBClassifier(
            n_estimators=500,
            max_depth=4,
            learning_rate=0.03,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_weight=5,
            gamma=0.1,
            reg_alpha=0.1,
            reg_lambda=1.0,
            scale_pos_weight=_spw2,
            eval_metric="logloss",
            random_state=42,
            n_jobs=-1,
        )
    else:
        model = RandomForestClassifier(
            n_estimators=500,
            max_depth=8,
            min_samples_leaf=5,
            max_features="sqrt",
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )

    model.fit(X_train, y_train)
    preds = model.predict(X_test)
    acc = accuracy_score(y_test, preds)
    f1 = f1_score(y_test, preds, zero_division=0)

    logger.info(
        "Final %s  acc=%.3f  f1=%.3f  train=%d  test=%d",
        model_type,
        acc,
        f1,
        len(X_train),
        len(X_test),
    )
    logger.info("\n%s", classification_report(y_test, preds))

    # Feature importance
    if hasattr(model, "feature_importances_"):
        imp = pd.Series(model.feature_importances_, index=X.columns)
        top10 = imp.nlargest(10)
        logger.info("Top-10 features:\n%s", top10.to_string())

    # Save model
    out_path = MODEL_DIR / f"{model_type}_macro.pkl"
    joblib.dump(model, out_path)
    logger.info("Saved model to %s", out_path)

    return model, {
        "model": model_type,
        "train_size": len(X_train),
        "test_size": len(X_test),
        "accuracy": round(acc, 4),
        "f1": round(f1, 4),
        "feature_count": X.shape[1],
        "features": list(X.columns),
    }


def oos_eval(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_oos: pd.DataFrame,
    y_oos: pd.Series,
    model_type: str = "xgb",
) -> dict:
    """
    Train on X_train/y_train, evaluate on a completely held-out X_oos/y_oos.

    The OOS set is never seen during training or hyperparameter selection.
    Reports accuracy, F1, and a one-sided binomial p-value testing H0: accuracy <= 0.5.

    The binomial test is more appropriate than a t-test here because we have
    a single OOS period (not multiple folds) and the test statistic is a count
    of correct predictions out of N independent Bernoulli trials.

    Statistical significance
    ------------------------
    The credible performance number is OOS accuracy (p-value from binomial test),
    not Sharpe ratio.  N=45 trades gives Sharpe SE ≈ ±0.54 — not statistically
    robust.  Need ~250 trades for SE ≤ ±0.3.
    """
    joblib = importlib.import_module("joblib")
    import xgboost as xgb
    from scipy.stats import binomtest

    RandomForestClassifier = importlib.import_module("sklearn.ensemble").RandomForestClassifier
    metrics = importlib.import_module("sklearn.metrics")
    accuracy_score = metrics.accuracy_score
    classification_report = metrics.classification_report
    f1_score = metrics.f1_score
    roc_auc_score = metrics.roc_auc_score

    _n_neg3 = float(np.nan_to_num((y_train == 0).sum(), nan=1.0))
    _n_pos3 = float(np.nan_to_num((y_train == 1).sum(), nan=0.0))
    _spw3 = _n_neg3 / max(_n_pos3, 1.0)
    _n_estimators = 20 if os.getenv("HOPEFX_CI") else 500
    if model_type == "xgb":
        model = xgb.XGBClassifier(
            n_estimators=_n_estimators,
            max_depth=4,
            learning_rate=0.03,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_weight=5,
            gamma=0.1,
            reg_alpha=0.1,
            reg_lambda=1.0,
            scale_pos_weight=_spw3,
            eval_metric="logloss",
            random_state=42,
            n_jobs=-1,
        )
    else:
        model = RandomForestClassifier(
            n_estimators=_n_estimators,
            max_depth=8,
            min_samples_leaf=5,
            max_features="sqrt",
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )

    model.fit(X_train, y_train)
    preds = model.predict(X_oos)
    acc = accuracy_score(y_oos, preds)
    f1 = f1_score(y_oos, preds, zero_division=0)
    n = len(y_oos)
    k = round(acc * n)

    # Accuracy SE: sqrt(p*(1-p)/n)
    acc_se = float(np.sqrt(max(float(np.nan_to_num(acc * (1 - acc), nan=0.0)) / max(n, 1), 0.0)))

    # AUC. `proba` is computed regardless of whether the AUC is meaningful:
    # these held-out probabilities are the drift reference, and a degenerate
    # label set makes the AUC undefined without making the distribution
    # unmeasured.
    proba = None
    try:
        _p = model.predict_proba(X_oos)
        proba = _p[:, 1] if _p.ndim == 2 and _p.shape[1] > 1 else _p[:, 0]
        auc = float(roc_auc_score(y_oos, proba))
    except (ValueError, TypeError, IndexError):
        auc = 0.5
    if not np.isfinite(auc):
        # scikit-learn 1.9 does not raise when the held-out labels are all one
        # class — it warns (UndefinedMetricWarning) and returns NaN. The except
        # above therefore never fired, the stated 0.5 fallback was unreachable,
        # and NaN reached the report: `json.dumps` writes a bare `NaN`, which
        # is not valid JSON and which any strict reader of training_report.json
        # rejects. 0.5 is the honest value — no discrimination.
        auc = 0.5

    # One-sided binomial test: H0 = p(correct) <= 0.5
    binom_result = binomtest(k, n, p=0.5, alternative="greater")
    p_value = float(binom_result.pvalue)

    # OOS date range
    oos_start = X_oos.index[0].date() if hasattr(X_oos.index[0], "date") else str(X_oos.index[0])
    oos_end = X_oos.index[-1].date() if hasattr(X_oos.index[-1], "date") else str(X_oos.index[-1])

    logger.info(
        "OOS %s  acc=%.3f±%.3f  f1=%.3f  auc=%.3f  n=%d  k=%d  p=%.4f  significant=%s",
        model_type.upper(),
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

    # Save OOS model
    out_path = MODEL_DIR / f"{model_type}_macro_oos.pkl"
    joblib.dump(model, out_path)
    logger.info("Saved OOS model to %s", out_path)

    # Feature importance
    if hasattr(model, "feature_importances_"):
        imp = pd.Series(model.feature_importances_, index=X_train.columns)
        top10 = {k: round(float(v), 6) for k, v in imp.nlargest(10).items()}
        logger.info("Top-10 OOS features: %s", top10)
    else:
        top10 = {}

    return {
        "model": model_type,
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
        "test": "one-sided binomial (H0: accuracy <= 0.5)",
        "top_features": top10,
        "sharpe_note": ("N=45 trades: Sharpe SE ≈ ±0.54. Use OOS accuracy as the credible performance number."),
        # The measured held-out distribution, kept so the drift detector has a
        # reference. Rounded to 6dp: a 504-element list of 17-digit floats is
        # noise in a report nobody diffs at that precision.
        "oos_probabilities": (
            [round(float(v), 6) for v in proba] if proba is not None else []
        ),
    }


def _write_drift_reference_sidecars(report: dict[str, Any]) -> None:
    """Write ``<model>_meta.json`` with the held-out OOS probabilities.

    The shape is the one ``ml/drift_detector._load_reference`` reads:
    ``{"oos_probabilities": [...], ...}``. Provenance travels with it so a
    reference cannot be mistaken for one from a different split.
    """
    written: dict[str, int] = {}
    for model_type in ("xgb", "rf"):
        oos = report.get(f"oos_{model_type}")
        if not oos:
            continue
        probs = oos.get("oos_probabilities") or []
        if not probs:
            logger.warning(
                "%s: no OOS probabilities in the evaluation result; "
                "writing no reference rather than an invented one",
                model_type,
            )
            continue
        meta = {
            "model": f"{model_type}_macro",
            "reference_kind": "held_out_oos",
            "oos_probabilities": probs,
            "n_reference": len(probs),
            "oos_period": oos.get("oos_period"),
            "oos_accuracy": oos.get("accuracy"),
            "oos_p_value_binomial": oos.get("p_value_binomial"),
            # Both names: `significant` is what this trainer has always emitted
            # and `oos_significant` is what train_advanced.py uses. A reader
            # that knows only one of them should not have to learn which
            # trainer wrote the file it is holding.
            "significant": oos.get("significant"),
            "oos_significant": oos.get("significant"),
            "trained_at": report.get("trained_at"),
            "symbol": report.get("symbol"),
            "source": "ml/train_with_macro.py",
            "note": (
                "Held-out out-of-sample probabilities. The drift detector "
                "compares live predictions against this distribution. It is "
                "NOT a training-set reference: those agree with the model by "
                "construction and cannot detect drift."
            ),
        }
        out_path = MODEL_DIR / f"{model_type}_macro_meta.json"
        with Path(out_path).open("w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        written[f"{model_type}_macro"] = len(probs)
        logger.info(
            "Wrote drift reference for %s_macro: %d OOS probabilities → %s",
            model_type,
            len(probs),
            out_path,
        )
    if not written:
        logger.warning("No drift reference sidecars were written")


def main():
    parser = argparse.ArgumentParser(
        description="Train XAUUSD direction models with macro features",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python ml/train_with_macro.py --years 50              # full history\n"
            "  python ml/train_with_macro.py --years 50 --oos-years 3  # 3-year OOS\n"
            "  python ml/train_with_macro.py --years 5 --no-macro    # quick test\n"
        ),
    )
    parser.add_argument(
        "--years",
        type=int,
        default=50,
        help="Years of daily history to request from Yahoo Finance (default: 50). "
        "yfinance clips to earliest available date (~1974 for GC=F).",
    )
    parser.add_argument(
        "--symbol",
        default="GC=F",
        help="Yahoo Finance symbol (default: GC=F)",
    )
    parser.add_argument(
        "--csv",
        default=None,
        help="Load OHLCV from a local CSV instead of Yahoo Finance. Use this "
        "when there is no egress, or to train against a pinned dataset whose "
        "provenance you control. Intraday files are resampled to daily.",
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
        default=5,
        help="Walk-forward CV splits (default: 5)",
    )
    parser.add_argument(
        "--oos-years",
        type=float,
        default=0.0,
        help=(
            "Reserve the last N years as a completely held-out OOS period. "
            "The model is trained on all data before this window and evaluated "
            "on it with a one-sided binomial p-value test. "
            "Default: 0 (no separate OOS period; use walk-forward CV only)."
        ),
    )
    args = parser.parse_args()

    # ── Fetch data ────────────────────────────────────────────────────────────
    if args.csv:
        ohlcv = load_gold_ohlcv_from_csv(args.csv)
        end_dt = ohlcv.index[-1].to_pydatetime().replace(tzinfo=UTC)
        start_dt = ohlcv.index[0].to_pydatetime().replace(tzinfo=UTC)
    else:
        ohlcv = fetch_gold_ohlcv(args.symbol, args.years)
        end_dt = datetime.now(UTC)
        start_dt = end_dt - timedelta(days=args.years * 365)

    macro_df = None
    # Macro features are fetched from the network; against a local CSV the
    # run is deliberately macro-free rather than silently half-joined.
    if not args.no_macro and not args.csv:
        macro_df = fetch_macro(start_dt, end_dt)
    elif args.csv and not args.no_macro:
        logger.info("--csv given: macro features skipped (they need network egress)")

    # ── Build features ────────────────────────────────────────────────────────
    logger.info("Building feature matrix (macro=%s)...", macro_df is not None)
    X, y = build_features(ohlcv, macro_df, prediction_horizon=args.horizon)
    logger.info("Feature matrix: %d rows × %d columns", *X.shape)

    # ── OOS split (if requested) ──────────────────────────────────────────────
    # The OOS period is carved off the END of the dataset before any model
    # training or CV.  It is never seen during training or hyperparameter
    # selection — this is the only valid way to estimate live performance.
    oos_n = 0
    X_cv, y_cv = X, y
    X_oos, y_oos = None, None

    if args.oos_years > 0:
        oos_n = round(args.oos_years * 252)  # ~252 trading days/year
        oos_n = min(oos_n, len(X) // 4)  # cap at 25% of data
        if oos_n < 100:
            # < 100 bars gives accuracy SE > ±0.05 — not meaningful for production.
            logger.warning(
                "--oos-years %.1f produces only %d bars (need >= 100 for SE <= ±0.05). "
                "Increase --oos-years or --years.",
                args.oos_years,
                oos_n,
            )
            oos_n = 0
        else:
            X_cv, y_cv = X.iloc[:-oos_n], y.iloc[:-oos_n]
            X_oos, y_oos = X.iloc[-oos_n:], y.iloc[-oos_n:]
            logger.info(
                "OOS split: train/CV=%d bars, OOS=%d bars (last %.1f years, %s → %s)",
                len(X_cv),
                oos_n,
                args.oos_years,
                X_oos.index[0].date() if hasattr(X_oos.index[0], "date") else X_oos.index[0],
                X_oos.index[-1].date() if hasattr(X_oos.index[-1], "date") else X_oos.index[-1],
            )

    # ── Walk-forward evaluation (on CV portion only) ──────────────────────────
    report = {
        "symbol": args.symbol,
        "years": args.years,
        "oos_years": args.oos_years,
        "macro_features": macro_df is not None,
        "feature_count": X.shape[1],
        "sample_count": len(X),
        "cv_sample_count": len(X_cv),
        "oos_sample_count": oos_n,
        "trained_at": datetime.now(UTC).isoformat(),
    }

    for model_type in ("xgb", "rf"):
        logger.info("\n=== Walk-forward CV: %s ===", model_type.upper())
        wf = walk_forward_eval(X_cv, y_cv, n_splits=args.splits, model_type=model_type)
        report[f"walkforward_{model_type}"] = wf
        logger.info(
            "%s  mean_acc=%.3f±%.3f  p=%.4f  significant=%s",
            model_type.upper(),
            wf["mean_accuracy"],
            wf["std_accuracy"],
            wf["p_value"],
            wf["significant"],
        )

    # ── Train final models (on CV portion) ───────────────────────────────────
    logger.info("\n=== Training final models ===")
    for model_type in ("xgb", "rf"):
        _, final_metrics = train_final_model(X_cv, y_cv, model_type=model_type)
        report[f"final_{model_type}"] = final_metrics

    # ── Held-out OOS evaluation ───────────────────────────────────────────────
    if X_oos is not None:
        logger.info("\n=== Held-out OOS evaluation (%d bars) ===", oos_n)
        for model_type in ("xgb", "rf"):
            oos_metrics = oos_eval(X_cv, y_cv, X_oos, y_oos, model_type=model_type)
            report[f"oos_{model_type}"] = oos_metrics

    # ── Measured OOS probability sidecar ──────────────────────────────────────
    # The drift detector compares live probabilities against a measured
    # out-of-sample reference and reports `reference_insufficient` without one.
    # The trainer produced those probabilities all along and threw them away:
    # `oos_eval` scored them, so only the accuracy survived. Writing them here
    # is what turns "6 unmeasured" into real verdicts.
    #
    # Only the held-out predictions are written. In-sample probabilities would
    # be a reference that agrees with the model by construction, and the KS
    # test would then report "stable" for a model that had drifted.
    if X_oos is not None:
        _write_drift_reference_sidecars(report)

    # ── Save report ───────────────────────────────────────────────────────────
    report_path = MODEL_DIR / "training_report.json"
    with Path(report_path).open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    logger.info("Training report saved to %s", report_path)

    # ── Summary ───────────────────────────────────────────────────────────────
    logger.info("\n" + "=" * 60)
    logger.info("TRAINING SUMMARY  (basic macro model — 65 stationary features)")
    logger.info("=" * 60)
    for model_type in ("xgb", "rf"):
        wf = report[f"walkforward_{model_type}"]
        fin = report[f"final_{model_type}"]
        logger.info("\n%s", model_type.upper())
        logger.info(
            f"  Walk-forward accuracy : {wf['mean_accuracy']:.3f} ± {wf['std_accuracy']:.3f}",
        )
        logger.info("  Walk-forward F1       : %.3f", wf["mean_f1"])
        mean_sharpe = wf.get("mean_sharpe", 0.0)
        logger.info(
            f"  Walk-forward Sharpe   : {mean_sharpe:.3f}  (annualised, 1-bar, no costs — N < 250: SE ≈ ±0.54)",
        )
        logger.info(
            f"  p-value (vs random)   : {wf['p_value']:.4f}"
            f"  {'✓ significant' if wf['significant'] else '✗ not significant'}",
        )
        logger.info("  Final holdout accuracy: %.3f", fin["accuracy"])
        logger.info("  Final holdout F1      : %.3f", fin["f1"])
        logger.info("  Features used         : %s", fin["feature_count"])
        if f"oos_{model_type}" in report:
            oos = report[f"oos_{model_type}"]
            sig = "✓ significant" if oos["significant"] else "✗ not significant"
            acc_se = oos.get("accuracy_se", 0.0)
            logger.info(
                f"  OOS period            : {oos.get('oos_period', 'n/a')}",
            )
            logger.info(
                f"  OOS accuracy          : {oos['accuracy']:.3f} ± {acc_se:.3f}  (n={oos['oos_size']})",
            )
            logger.info("  OOS F1                : %.3f", oos["f1"])
            logger.info("  OOS AUC               : %.3f", oos.get("auc", 0.0))
            logger.info("  OOS p-value (binomial): %.4f  %s", oos["p_value_binomial"], sig)

    logger.info("")
    logger.info("  ─── Sharpe significance ─────────────────────────────────────")
    logger.info("  N=45 trades: Sharpe SE ≈ ±0.54 (need ~250 for SE ≤ ±0.3).")
    logger.info("  Credible performance number: OOS accuracy (p-value above).")
    logger.info("  Do NOT commit live capital until 30+ days paper trading done.")
    logger.info("  ─────────────────────────────────────────────────────────────")
    logger.info("=" * 60)

    return report


if __name__ == "__main__":
    main()
