# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/ab_baseline.py
=================
A/B measurement: does the ML model actually beat the rule baseline?

The decision engine runs a rule-based signal (Phase 1) and then an ML
"enrichment" (Phase 2). Nobody had measured whether Phase 2 adds anything over
Phase 1 on the SAME out-of-sample bars — so this harness answers exactly that.

It builds the production feature matrix and target, carves a leakage-safe OOS
window (purging the label horizon at the boundary), then on that identical OOS
set computes:

  * baseline  — a transparent EMA20-vs-EMA50 trend rule (the kind of indicator
                Phase 1's StrategyBrain votes on),
  * ml        — a calibrated XGBoost trained on the in-sample window (same
                pipeline as oos_eval_advanced),
  * ml_filter — baseline trades taken only when the ML agrees (ML as a filter).

For each it reports directional accuracy and a trade-level Sharpe on the actual
forward returns, plus the ML "lift" (ml_acc - baseline_acc). The verdict is
printed and written to ml/saved_models/ab_baseline_report.json.

Usage
-----
    python ml/ab_baseline.py --csv data/XAUUSD_clean.csv --horizon 5 --oos-years 3
    python ml/ab_baseline.py --smoke      # synthetic data, ~5s, for CI/tests

This is a *measurement* tool — it never writes or promotes a model.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Allow `python ml/ab_baseline.py` to resolve top-level packages (ml.*), matching
# ml/train_advanced.py's bootstrap.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

logger = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parent / "saved_models"
REPORT_PATH = MODEL_DIR / "ab_baseline_report.json"


# ─────────────────────────────────────────────────────────────────────────────
# Rule baseline — the Phase-1-style signal
# ─────────────────────────────────────────────────────────────────────────────


def rule_baseline_signal(df: pd.DataFrame, fast: int = 20, slow: int = 50) -> pd.Series:
    """EMA(fast) > EMA(slow) → predict up (1), else down (0).

    A deliberately simple, transparent trend rule — representative of the
    technical-indicator consensus the rule engine (StrategyBrain) produces, so
    the comparison isolates the ML's marginal value rather than baseline tuning.
    """
    close = df["close"].astype(float)
    ema_fast = close.ewm(span=fast, adjust=False).mean()  # healer: ignore — EMA on cleaned close series; no NaN source
    ema_slow = close.ewm(span=slow, adjust=False).mean()  # healer: ignore — EMA on cleaned close series; no NaN source
    return (ema_fast > ema_slow).astype(int)


# ─────────────────────────────────────────────────────────────────────────────
# Metrics
# ─────────────────────────────────────────────────────────────────────────────


def _trade_sharpe(returns: np.ndarray, periods_per_year: int = 252) -> float:
    """Annualised Sharpe of a per-trade return series (0.0 if < 2 or flat)."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if r.size < 2:
        return 0.0
    sd = float(np.std(r, ddof=1))
    if sd < 1e-12:
        return 0.0
    return float(
        np.mean(r) / sd * np.sqrt(periods_per_year)
    )  # healer: ignore — sd guarded above (if sd < 1e-12: return 0.0)


#: Round-trip cost charged per trade, in basis points, when a caller asks for a
#: cost-aware run. Deliberately the same 2.5 bps the ledger behind Gate D
#: deducts, so the two Sharpe figures are finally the same quantity. Owner
#: decision OD-05 (2026-11-14).
DEFAULT_COST_BPS = 2.5


def _directional_pnl(pred: np.ndarray, fwd_ret: np.ndarray, cost_bps: float = 0.0) -> np.ndarray:
    """Long when pred==1, short when pred==0; PnL = position * forward return.

    ``cost_bps`` deducts a round-trip cost from EVERY trade — wins and losses
    alike, since a spread is paid either way. Subtracting it only from winners
    would flatter the strategy exactly where flattery is most expensive.

    Zero by default: existing callers and the committed report keep their
    historical numbers, and a gate that silently changed meaning would be worse
    than one that was costless and said so.
    """
    position = np.where(np.asarray(pred) == 1, 1.0, -1.0)
    gross = position * np.asarray(fwd_ret, dtype=float)
    if cost_bps:
        gross = gross - (float(cost_bps) / 10_000.0)
    return gross


# ─────────────────────────────────────────────────────────────────────────────
# A/B run
# ─────────────────────────────────────────────────────────────────────────────


def _health_block(probabilities: np.ndarray) -> dict[str, Any]:
    """`ml.prediction_health` for the report, or a stated inability to measure.

    Returns the findings rather than raising: `ab_baseline` is a measurement tool,
    and "the model could not classify" is a measurement.
    """
    try:
        from ml.prediction_health import check_probabilities

        health = check_probabilities(probabilities)
        return {
            "healthy": health.healthy,
            "up_share": round(health.up_share, 4),
            "distinct": health.distinct,
            "findings": health.findings,
            "summary": health.summary(),
        }
    except Exception as exc:
        return {"healthy": None, "findings": [f"check did not run: {exc}"]}


def run_ab(
    df: pd.DataFrame,
    horizon: int = 5,
    oos_years: float = 3.0,
    min_move_atr: float = 0.25,
    n_estimators: int = 300,
    cost_bps: float = 0.0,
) -> dict[str, Any]:
    """Run the baseline-vs-ML A/B on a single OHLCV frame. Returns a report dict.

    ``cost_bps`` charges a round-trip cost per trade (OD-05). Off by default so
    the committed report stays reproducible; Gate M passes ``DEFAULT_COST_BPS``.
    """
    import xgboost as xgb

    accuracy_score = importlib.import_module("sklearn.metrics").accuracy_score
    Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
    StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

    from ml.advanced_features import build_advanced_features

    horizon = max(int(horizon), 1)

    # 1. Production feature matrix + target (same builder as training).
    X, y = build_advanced_features(
        df, macro_df=None, horizon=horizon, use_filtered_target=True, min_move_atr=min_move_atr
    )
    if len(X) < 120:
        raise ValueError(f"Too few samples after feature build ({len(X)}); need >= 120.")

    # 2. Forward returns aligned to the feature index (for trade-level PnL).
    close = df["close"].astype(float)
    fwd = close.shift(-horizon) / close - 1.0
    fwd = fwd.reindex(X.index)

    # 3. Leakage-safe OOS split: carve the tail, then purge `horizon` boundary
    #    bars whose labels reach into the OOS window.
    oos_n = int(round(oos_years * 252))
    oos_n = min(oos_n, int(len(X) * 0.40))
    if oos_n < 60:
        oos_n = max(int(len(X) * 0.25), 30)
    X_cv, y_cv = X.iloc[:-oos_n], y.iloc[:-oos_n]
    X_oos, y_oos = X.iloc[-oos_n:], y.iloc[-oos_n:]
    if len(X_cv) > horizon:
        X_cv, y_cv = X_cv.iloc[:-horizon], y_cv.iloc[:-horizon]
    fwd_oos = fwd.reindex(X_oos.index).to_numpy()
    y_oos_arr = y_oos.to_numpy()

    # Record the purge, checked by ml.validation's own leakage assertion: each
    # training bar's label ends `horizon` bars later and must not reach OOS.
    from ml.validation.purged_cv import LeakageError, assert_no_leakage

    n_all = len(X)
    train_idx = list(range(len(X_cv)))
    test_idx = list(range(len(X) - oos_n, len(X)))
    t1 = [min(i + horizon, n_all - 1) for i in range(n_all)]
    try:
        assert_no_leakage(train_idx, test_idx, t1)
        leakage = {"purged": True, "purge_bars": len(X) - oos_n - len(X_cv), "horizon": horizon}
    except LeakageError as exc:
        leakage = {"purged": False, "purge_bars": len(X) - oos_n - len(X_cv), "horizon": horizon, "error": str(exc)}

    if len(np.unique(y_cv)) < 2:
        raise ValueError("Training window has a single class — cannot fit ML.")

    # 4. ML predictions on OOS (same calibrated-XGB pipeline as oos_eval_advanced).
    base = xgb.XGBClassifier(
        n_estimators=n_estimators,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.75,
        colsample_bytree=0.75,
        min_child_weight=3,
        eval_metric="logloss",
        random_state=42,
        n_jobs=1,
    )
    # Calibration is fitted OUTSIDE CalibratedClassifierCV, on contiguous folds.
    #
    # The previous construction was
    #   CalibratedClassifierCV(base, method="isotonic", cv=3)
    # whose default cv=3 is a shuffled KFold over autocorrelated daily bars, and
    # whose shipped artifact had a fold with an isotonic floor of exactly 0.500 —
    # structurally unable to predict "down". See
    # docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md. Fitting the map here means the
    # fold boundaries are ours (ordered, never crossing), the thresholds are
    # readable, and a degenerate map can be refused instead of averaged in.
    #
    # No hyperparameter below this line changed. The acceptance criteria for this
    # change were committed before it ran: docs/audit/CALIBRATION-FIX-ACCEPTANCE-CRITERIA.md
    from ml.temporal_calibration import calibrate_temporally

    def _fit_raw(train_X, train_y):
        pipe = Pipeline([("scaler", StandardScaler()), ("model", base)])
        pipe.fit(train_X, train_y)
        return pipe

    def _oof_probabilities(train_X, train_y, folds: int = 3):
        """Out-of-fold probabilities in date order, from contiguous splits."""
        n = len(train_X)
        edges = np.linspace(0, n, folds + 2, dtype=int)
        out = np.full(n, np.nan)
        for i in range(folds):
            train_slice = slice(0, edges[i + 1])
            hold_slice = slice(edges[i + 1], edges[i + 2])
            if hold_slice.start >= hold_slice.stop:
                continue
            pipe = _fit_raw(train_X.iloc[train_slice], train_y.iloc[train_slice])
            out[hold_slice] = pipe.predict_proba(train_X.iloc[hold_slice])[:, 1]
        return out

    raw_train_proba = _oof_probabilities(X_cv, y_cv)
    usable = ~np.isnan(raw_train_proba) & np.isfinite(raw_train_proba)
    if usable.sum() < 60:
        raise ValueError(f"too few usable out-of-fold probabilities ({int(usable.sum())}) to calibrate")

    model = _fit_raw(X_cv, y_cv)
    raw_oos = model.predict_proba(X_oos)[:, 1]
    ml_proba, calibration = calibrate_temporally(raw_train_proba[usable], y_cv.to_numpy()[usable], raw_oos, cv=3)
    ml_pred = (ml_proba >= 0.5).astype(int)

    # 5. Baseline predictions on the same OOS bars.
    base_pred = rule_baseline_signal(df).reindex(X_oos.index).fillna(0).astype(int).to_numpy()

    # 6. Metrics.
    base_acc = float(accuracy_score(y_oos_arr, base_pred))
    ml_acc = float(accuracy_score(y_oos_arr, ml_pred))

    base_pnl = _directional_pnl(base_pred, fwd_oos, cost_bps)
    ml_pnl = _directional_pnl(ml_pred, fwd_oos, cost_bps)

    # ML-as-filter: only take the baseline trade when ML agrees with it.
    agree = ml_pred == base_pred
    n_agree = int(agree.sum())
    filt_pnl = base_pnl[agree]
    filt_acc = float(accuracy_score(y_oos_arr[agree], base_pred[agree])) if n_agree > 0 else 0.0

    lift = ml_acc - base_acc
    report: dict[str, Any] = {
        "oos_bars": int(len(y_oos_arr)),
        "horizon": horizon,
        "baseline": {
            "accuracy": round(base_acc, 4),
            "sharpe": round(_trade_sharpe(base_pnl), 4),
            "mean_return": round(float(np.nanmean(base_pnl)), 6),
            "trades": int(len(base_pnl)),
        },
        "ml": {
            "accuracy": round(ml_acc, 4),
            "sharpe": round(_trade_sharpe(ml_pnl), 4),
            "mean_return": round(float(np.nanmean(ml_pnl)), 6),
            "trades": int(len(ml_pnl)),
            "mean_confidence": round(float(np.mean(np.abs(ml_proba - 0.5)) * 2), 4),
            # Per-trade costed returns, so Gate M can compute PSR/DSR itself.
            "trade_returns": [round(float(v), 8) for v in ml_pnl],
        },
        "ml_as_filter": {
            "accuracy": round(filt_acc, 4),
            "sharpe": round(_trade_sharpe(filt_pnl), 4),
            "mean_return": round(float(np.nanmean(filt_pnl)) if n_agree else 0.0, 6),
            "trades": n_agree,
            "agreement_rate": round(n_agree / max(len(base_pred), 1), 4),
        },
        "cost_bps_per_trade": cost_bps,
        "leakage": leakage,
        "oos_start": str(X_oos.index[0].date()) if hasattr(X_oos.index[0], "date") else str(X_oos.index[0]),
        # The fitted object's health, not its score. `ml` above reports accuracy
        # and Sharpe, both of which are computed correctly from a degenerate
        # prediction vector — so they cannot detect one. This can.
        "prediction_health": _health_block(ml_proba),
        # Which calibration branch ran, and every fold's fitted floor. Without
        # this a degenerate fold is inferable only from a collapsed output —
        # which is exactly how it went unnoticed for sixty configurations.
        "calibration": calibration.as_dict(),
        "calibration_summary": calibration.summary(),
        # The per-bar OOS window, so Gate M recomputes its edge check (accuracy
        # against every simple baseline with a paired block bootstrap, AUC, and
        # costed economics) from the data instead of trusting a summary
        # (ADR 0075, accepted by 0077). Forward returns are GROSS: the gate charges its
        # own measured cost. Aligned row for row with ``ml.trade_returns``.
        "oos_series": {
            "y": [int(v) for v in y_oos_arr],
            "ml_proba": [round(float(v), 6) for v in ml_proba],
            "baseline_pred": [int(v) for v in base_pred],
            "fwd_return": [round(float(v), 8) for v in fwd_oos],
        },
        "ml_accuracy_lift": round(lift, 4),
        "ml_beats_baseline": bool(ml_acc > base_acc),
        "verdict": _verdict(base_acc, ml_acc, lift),
    }
    return report


def _verdict(base_acc: float, ml_acc: float, lift: float) -> str:
    if lift >= 0.03:
        return f"ML adds real value (+{lift * 100:.1f}pp directional accuracy over the rule baseline)."
    if lift > 0.005:
        return f"ML edges out the baseline (+{lift * 100:.1f}pp) — marginal; verify on more OOS bars."
    if lift >= -0.005:
        return "ML ties the rule baseline — Phase 2 is not adding directional value; fix the model or features before investing further."
    return f"ML UNDERPERFORMS the rule baseline ({lift * 100:.1f}pp) — investigate before trusting Phase 2."


# ─────────────────────────────────────────────────────────────────────────────
# Data loading / CLI
# ─────────────────────────────────────────────────────────────────────────────


def _synthetic_ohlcv(n: int = 1500, seed: int = 7) -> pd.DataFrame:
    """Deterministic synthetic gold-like series for smoke runs / tests."""
    rng = np.random.default_rng(seed)
    drift = np.linspace(0, 0.4, n)
    price = 1800.0 * np.exp(
        np.cumsum(rng.normal(0, 0.01, n)) + drift
    )  # healer: ignore — synthetic smoke-mode generator; inputs are rng normals
    idx = pd.date_range("2015-01-01", periods=n, freq="D")
    high = price * (1 + np.abs(rng.normal(0, 0.004, n)))
    low = price * (1 - np.abs(rng.normal(0, 0.004, n)))
    return pd.DataFrame(
        {"open": price, "high": high, "low": low, "close": price, "volume": rng.integers(1000, 5000, n)},
        index=idx,
    )


def _load_csv(path: str, *, include_synthetic: bool | None = None) -> pd.DataFrame:
    """The A/B's bars: synthetic bars dropped unless asked for (2026-12-13).

    A flat bar (open == high == low == close) or a row the file tags
    ``is_synthetic`` is not a market print (``core.bar_provenance``); Gate M used
    to score on 813 of them in the frozen gold file. ``include_synthetic`` (or
    ``AB_INCLUDE_SYNTHETIC=1``) keeps them, to reproduce a figure recorded before
    this default. The count dropped is logged.
    """
    import os

    from core.bar_provenance import drop_synthetic_bars

    if include_synthetic is None:
        include_synthetic = os.getenv("AB_INCLUDE_SYNTHETIC", "").strip().lower() in ("1", "true", "yes")
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    ts = cols.get("timestamp") or cols.get("date") or cols.get("time")
    if ts:
        dt = pd.to_datetime(df[ts], errors="coerce", utc=True)
        df.index = dt.dt.tz_localize(None)
        df = df.drop(columns=[ts])
    df.columns = [c.lower() for c in df.columns]
    if not include_synthetic:
        df, counts = drop_synthetic_bars(df)
        if counts:
            logger.info(
                "A/B data: dropped %d synthetic bar(s) from %s (%s); AB_INCLUDE_SYNTHETIC=1 keeps them",  # healer: ignore
                sum(counts.values()),
                path,
                ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
            )
    return df[["open", "high", "low", "close", "volume"]].dropna()


def _refuse_invalid_dataset(csv_path: str) -> None:
    """Refuse to measure on bars that fail the dataset's own audit.

    Every Gate M verdict up to 2026-11-14 was computed on `data/XAUUSD_40Y.csv`,
    which fails two of its own blocking checks — 463 bars (7.01%) with
    impossible OHLC geometry and 31 weekend bars. An impossible bar silently
    corrupts every ATR, range and breakout feature derived from it, so the
    accuracy, Sharpe and lift that come out the other side are measurements of
    a contaminated input rather than of the model.

    `data/frozen/XAUUSD_40Y_frozen.csv` is the cleaned artifact: same source,
    weekend bars dropped and the high/low envelope widened to contain open and
    close (open and close are never altered, so the direction target is
    unchanged). It passes every blocking check.

    This is a PRECONDITION, not a hyperparameter. It does not change how the
    model is fitted and it does not move a number in either direction; it
    refuses to produce a number at all from a file that cannot support one. A
    measurement tool that silently accepts an invalid input is how 7% broken
    bars end up inside a "measured" Sharpe.
    """
    from data_layer.orchestrator import audit_dataset as audit

    result = audit(Path(csv_path))
    if not result.blocking_failures:
        return
    detail = "; ".join(f"{c.name} ({c.detail})" for c in result.blocking_failures)
    cleaned = Path("data/frozen/XAUUSD_40Y_frozen.csv")
    hint = (
        f"\n\nThe cleaned artifact is {cleaned} "
        f"(sha256 c102c2e1…, {cleaned.exists() and 'present' or 'MISSING'}), which passes every "
        "blocking check. Re-run against it."
        if cleaned.exists()
        else "\n\nNo cleaned artifact is present; freeze one with scripts/freeze_market_dataset.py."
    )
    raise SystemExit(
        f"REFUSED — {csv_path} fails {len(result.blocking_failures)} blocking dataset check(s): "
        f"{detail}. Measuring a model on this file would report a contaminated input as a "
        f"model result.{hint}"
    )


def _record_trial(args: argparse.Namespace, report: dict[str, Any]) -> None:
    """Append this run to the experiment tracker: the DSR's N is these trials.

    ``n_obs`` is the autocorrelation-adjusted sample size, because horizon-h
    returns overlap and a raw count would overstate the evidence.
    """
    import subprocess  # nosec B404 — fixed argv, reads the commit only

    from ml.experiment_tracker import DatasetRef, ExperimentStore, sha256_file
    from ml.validation.selection_bias import effective_sample_size, moments

    rets = [float(v) for v in report["ml"]["trade_returns"]]
    if len(rets) < 3:
        return
    m = moments(rets)
    if not m.std > 0:
        return
    try:
        commit = subprocess.run(  # nosec B603 B607
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=str(Path(__file__).resolve().parents[1]),
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "0000000"
    datasets = [DatasetRef(str(args.csv), sha256_file(args.csv))] if args.csv else []
    store = ExperimentStore(args.trial_store)
    rid = store.start_run(
        author="ml.ab_baseline",
        git_commit=commit,
        entrypoint="ml.ab_baseline",
        datasets=datasets,
        feature_set_id="advanced_features",
        hyperparameters={
            "horizon": args.horizon,
            "oos_years": args.oos_years,
            "cost_bps": args.cost_bps,
            "end_date": args.end_date or "",
        },
        seed=42,
    )
    store.finish_run(
        rid,
        metrics={
            "sharpe": m.mean / m.std,
            "n_obs": float(round(effective_sample_size(rets))),
            "skew": m.skew,
            "kurtosis": m.kurtosis,
        },
    )


def _record_ledger_trial(args: argparse.Namespace, report: dict[str, Any], n_est: int) -> None:
    """Append this run to Gate M's committed trial ledger, once per configuration."""
    from ml.experiment_tracker import sha256_file
    from ml.validation import trial_ledger
    from ml.validation.selection_bias import effective_sample_size, moments

    rets = [float(v) for v in report["ml"]["trade_returns"]]
    if len(rets) < 3:
        return
    m = moments(rets)
    if not m.std > 0:
        return
    config = {
        "data_sha256": sha256_file(args.csv) if args.csv and not args.smoke else "synthetic",
        "feature_set": "advanced_features",
        # The measuring code is part of the configuration: a changed pipeline is
        # a new trial, an unchanged rerun is not.
        "code_sha256": {
            name: sha256_file(Path(__file__).resolve().parent / name)
            for name in ("ab_baseline.py", "advanced_features.py", "temporal_calibration.py", "prediction_health.py")
        },
        "horizon": args.horizon,
        "oos_years": args.oos_years,
        "min_move_atr": args.min_move,
        "cost_bps": args.cost_bps,
        "end_date": args.end_date or "",
        "dev_only": bool(args.dev_only),
        "last_bar_read": report["last_bar_read"],
        "model": {
            "kind": "xgboost+temporal_isotonic",
            "n_estimators": n_est,
            "max_depth": 5,
            "learning_rate": 0.05,
            "subsample": 0.75,
            "colsample_bytree": 0.75,
            "min_child_weight": 3,
            "random_state": 42,
        },
    }
    added = trial_ledger.append(
        args.trial_ledger,
        config,
        {
            "sharpe": m.mean / m.std,
            "n_obs": float(round(effective_sample_size(rets))),
            "skew": m.skew,
            "kurtosis": m.kurtosis,
        },
    )
    logger.info("Trial ledger %s: %s", args.trial_ledger, "appended" if added else "configuration already recorded")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="A/B: ML model vs rule baseline on OOS")
    ap.add_argument("--csv", type=str, default=None, help="OHLCV CSV path")
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--oos-years", type=float, default=3.0)
    ap.add_argument("--min-move", type=float, default=0.25)
    ap.add_argument(
        "--end-date",
        type=str,
        default=None,
        help=(
            "Pin the measurement window: drop bars after this YYYY-MM-DD before the "
            "split, so a history refresh cannot move the goalposts (ADR 0058). The "
            "pinned date and its re-freeze policy are recorded in the ADR; unset "
            "measures the newest data, which is what a fresh investigation wants."
        ),
    )
    ap.add_argument(
        "--cost-bps",
        type=float,
        default=0.0,
        help=(
            "Round-trip cost charged per trade, in basis points (OD-05). 0 keeps "
            "the historical costless numbers; Gate M passes 2.5, the same figure "
            "the Gate D ledger deducts, so both Sharpes measure one quantity."
        ),
    )
    ap.add_argument(
        "--trial-ledger",
        type=str,
        default=None,
        help="Append this run to Gate M's hash-chained trial ledger (deduplicated by configuration).",
    )
    ap.add_argument(
        "--dev-only",
        action="store_true",
        help="Drop every bar on or after ml.benchmark.data.FROZEN_TEST_START before measuring.",
    )
    ap.add_argument(
        "--trial-store",
        type=str,
        default=None,
        help=(
            "Record this run as a finished trial of 'ml.ab_baseline' in the "
            "experiment tracker at this path, so Gate M's DSR counts every try."
        ),
    )
    ap.add_argument(
        "--smoke", action="store_true", help="synthetic data, fast"
    )  # healer: ignore — argparse help text, not production data
    args = ap.parse_args()

    if args.smoke or not args.csv:
        logger.info("Running A/B on synthetic data (smoke)")
        df = _synthetic_ohlcv()
        n_est = 120
    else:
        # Precondition, before a single bar is read. There is no flag to skip
        # it: a "just give me the number" switch is exactly how the contaminated
        # figure got quoted for as long as it did.
        _refuse_invalid_dataset(args.csv)
        logger.info("Loading %s (dataset audit passed)", args.csv)
        df = _load_csv(args.csv)
        n_est = 300

    if args.dev_only:
        # Owner decision 2026-11-30: Gate M scores on development data only.
        # Every bar on or after the frozen test split is dropped BEFORE
        # features, labels or the split see the frame.
        from ml.benchmark.data import FROZEN_TEST_START

        cut = pd.Timestamp(FROZEN_TEST_START)
        if df.index.tz is not None:
            cut = cut.tz_localize(df.index.tz)
        df = df[df.index < cut]
        if df.empty:
            raise SystemExit("--dev-only: no bar precedes the frozen test split")

    if args.end_date:
        end = pd.Timestamp(args.end_date)
        if end.tzinfo is None:
            end = end.tz_localize(None)
        before = len(df)
        df = df[df.index <= end]
        if df.empty:
            raise SystemExit(f"--end-date {args.end_date}: every bar is newer; nothing to measure")
        logger.info(
            "Window pinned at %s — %d of %d bars measured (ADR 0058)",
            df.index[-1].date(),
            len(df),
            before,
        )

    report = run_ab(
        df,
        horizon=args.horizon,
        oos_years=args.oos_years,
        min_move_atr=args.min_move,
        n_estimators=n_est,
        cost_bps=args.cost_bps,
    )
    # The window the measurement actually saw, so a reader (and the gate) can
    # tell a pinned window from a drifted one without trusting the CSV mtime.
    report["window_end"] = str(df.index[-1].date())
    report["last_bar_read"] = str(df.index.max().date())
    report["dev_only"] = bool(args.dev_only)

    if args.trial_ledger:
        _record_ledger_trial(args, report, n_est)

    if args.trial_store:
        _record_trial(args, report)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2))

    logger.info("\n%s", "=" * 64)
    logger.info("A/B — ML vs RULE BASELINE  (OOS bars: %d, horizon: %d)", report["oos_bars"], report["horizon"])
    logger.info("=" * 64)
    logger.info(
        "  baseline   acc=%.3f  sharpe=%.2f  (n=%d)",
        report["baseline"]["accuracy"],
        report["baseline"]["sharpe"],
        report["baseline"]["trades"],
    )
    logger.info(
        "  ml         acc=%.3f  sharpe=%.2f  (n=%d)",
        report["ml"]["accuracy"],
        report["ml"]["sharpe"],
        report["ml"]["trades"],
    )
    logger.info(
        "  ml_filter  acc=%.3f  sharpe=%.2f  (n=%d, agree=%.0f%%)",
        report["ml_as_filter"]["accuracy"],
        report["ml_as_filter"]["sharpe"],
        report["ml_as_filter"]["trades"],
        report["ml_as_filter"]["agreement_rate"] * 100,
    )
    logger.info("  ML lift    %+.1fpp", report["ml_accuracy_lift"] * 100)
    logger.info("  VERDICT: %s", report["verdict"])
    logger.info("=" * 64)
    logger.info("Report → %s", REPORT_PATH)


if __name__ == "__main__":
    main()
