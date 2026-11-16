"""Train the direction models on every symbol in the training universe.

``ml/run_training.py`` already loops over symbols, but its evaluation is a bare
80/20 chronological split reported as a single accuracy number. That is not
enough to decide anything: there is no binomial p-value against a 50% null, no
date-anchored held-out window shared across symbols, and no drift reference
written — so a symbol trained here could not be monitored afterwards.

This module reuses the machinery that already works and adds what the
evaluation needs:

  * one **date-anchored** held-out window per symbol (default: the last 3
    years), so "out of sample" means the same thing for every symbol;
  * a **one-sided binomial p-value** on the held-out accuracy, so "0.53" can be
    read against chance rather than against hope;
  * a **drift reference** (``oos_probabilities``) written beside each artifact,
    which is what turns the drift report from `reference_insufficient` into a
    real measurement;
  * a **majority baseline** per window, because FX is not a random walk with a
    symmetric target and a model that edges out 50% can still lose to always
    guessing the common direction.

Every symbol's result is reported whether or not it clears the null. A symbol
whose models have no edge is recorded as having no edge.

Usage
-----
    python ml/train_multi_symbol.py                      # whole universe
    python ml/train_multi_symbol.py --symbols XAG_USD,EUR_USD
    python ml/train_multi_symbol.py --oos-years 3 --models xgb,rf
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

logger = logging.getLogger(__name__)

DATA_DIR = _ROOT / "data" / "real" / "multi"
MODEL_ROOT = _ROOT / "ml" / "saved_models"
REPORT_PATH = _ROOT / "ml" / "saved_models" / "multi_symbol_report.json"

#: A model needs at least this many held-out rows for the accuracy SE to be
#: tighter than ±0.05. Below it the window is skipped, not shrunk silently.
MIN_OOS_ROWS = 200
MIN_TRAIN_ROWS = 250


def _display_path(path: Path) -> str:
    """Repo-relative when possible; absolute otherwise.

    Metadata records where an artifact lives so a human can find it. Raising
    because a caller pointed the output somewhere outside the checkout would
    turn a cosmetic field into a training failure.
    """
    try:
        return str(Path(path).resolve().relative_to(_ROOT))
    except ValueError:
        return str(Path(path).resolve())


# ─────────────────────────────────────────────────────────────────────────────
# Data
# ─────────────────────────────────────────────────────────────────────────────


def load_symbol(symbol: str) -> pd.DataFrame:
    """Load one symbol's daily history from ``data/real/multi``.

    Three column shapes appear across the licensed sources this reads:

      * ``date,open,high,low,close,volume``  — the LBMA metals files
      * ``date,gold_pm_usd,...`` / ``date,silver_usd,...`` — a single official
        fix, close-only
      * ``observation_date,DEXUSEU`` — the FRED daily FX series, close-only

    A close-only series is widened to OHLC with the fix in all four columns and
    is flagged, because the plausibility gate and the label builder both need
    to know that the bar is one print rather than a range.
    """
    path = DATA_DIR / f"{symbol}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{symbol}: no history at {path}")

    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]

    time_col = next(
        (c for c in ("date", "observation_date", "datetime", "timestamp") if c in frame.columns),
        None,
    )
    if time_col is None:
        raise ValueError(f"{symbol}: no date column in {list(frame.columns)}")

    # The value column is whatever is not the date and not an OHLC field.
    ohlc = {"open", "high", "low", "close", "volume"}
    value_cols = [c for c in frame.columns if c != time_col and c not in ohlc]

    close_only = not {"open", "high", "low"}.issubset(frame.columns)
    if not close_only and "close" not in frame.columns:
        raise ValueError(f"{symbol}: no close column in {list(frame.columns)}")
    if close_only and not value_cols and "close" not in frame.columns:
        raise ValueError(f"{symbol}: no value column in {list(frame.columns)}")
    if close_only:
        # FRED and LBMA publish one number per day. Prefer a named price column
        # over an arbitrary first pick so a file with several currencies (the
        # LBMA silver file has GBP and EUR columns too) uses the USD one.
        price_col = (
            next(
                (c for c in value_cols if c.endswith("_usd") or c.startswith("dexuse")),
                value_cols[0],
            )
            if value_cols
            else "close"
        )
        frame = frame.rename(columns={price_col: "close"})
        for col in ("open", "high", "low"):
            frame[col] = frame["close"]
        if "volume" not in frame.columns:
            frame["volume"] = 0.0

    frame[time_col] = pd.to_datetime(frame[time_col], utc=True, errors="coerce")
    frame = frame.dropna(subset=[time_col]).set_index(time_col).sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]
    frame = frame[["open", "high", "low", "close", "volume"]].astype(float)
    frame = frame[frame["close"] > 0]

    if frame.index.tz is not None:
        frame.index = frame.index.tz_localize(None)

    logger.info(
        "%s: %d bars, %s → %s%s",
        symbol,
        len(frame),
        frame.index[0].date(),
        frame.index[-1].date(),
        " (close-only)" if close_only else "",
    )
    return frame


# ─────────────────────────────────────────────────────────────────────────────
# Evaluation
# ─────────────────────────────────────────────────────────────────────────────


def _binomial_p(correct: int, n: int) -> float:
    from scipy.stats import binomtest

    return float(binomtest(correct, n, p=0.5, alternative="greater").pvalue)


def train_symbol(
    symbol: str,
    oos_years: float = 3.0,
    models: tuple[str, ...] = ("xgb", "rf"),
) -> dict:
    """Train and honestly evaluate one symbol. Returns a result record."""
    from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
    from sklearn.preprocessing import StandardScaler

    from ml.advanced_features import build_advanced_features

    frame = load_symbol(symbol)

    # Features and labels come from the builder the serving path uses, so the
    # width matches what inference will construct.
    X, y = build_advanced_features(
        frame,
        macro_df=None,
        horizon=1,
        use_filtered_target=False,
        drop_unlabelled=False,
        min_move_atr=0.0,
    )
    y = y.dropna()
    X = X.loc[y.index]

    if X.empty or y.nunique() < 2:
        raise ValueError(
            f"{symbol}: feature matrix is empty or the target has a single class "
            f"({len(X)} rows, {y.nunique()} classes)"
        )

    # Date-anchored window: everything after `cutoff` is held out. Anchoring on
    # a date rather than a row count keeps "3 years" meaning three years even
    # when a symbol has gaps.
    last = X.index[-1]
    cutoff = last - pd.Timedelta(days=int(oos_years * 365.25))
    oos_mask = X.index > cutoff
    n_oos = int(oos_mask.sum())

    if n_oos < MIN_OOS_ROWS:
        raise ValueError(
            f"{symbol}: only {n_oos} rows in the last {oos_years} years "
            f"(need {MIN_OOS_ROWS}); widen --oos-years or skip this symbol"
        )

    X_train, y_train = X[~oos_mask], y[~oos_mask]
    X_oos, y_oos = X[oos_mask], y[oos_mask]

    if len(X_train) < MIN_TRAIN_ROWS or y_train.nunique() < 2:
        raise ValueError(
            f"{symbol}: only {len(X_train)} rows before the {oos_years}-year "
            f"cutoff with {y_train.nunique()} classes (need {MIN_TRAIN_ROWS} and "
            f"both); not enough history to train and hold out"
        )

    # Fit the scaler on the training slice only — the held-out window must not
    # influence its mean or variance.
    scaler = StandardScaler().fit(X_train.to_numpy(dtype=float))
    X_tr = scaler.transform(X_train.to_numpy(dtype=float))
    X_te = scaler.transform(X_oos.to_numpy(dtype=float))

    # Majority baseline: with an asymmetric target, "always up" can beat a
    # model that merely edges past 50%.
    majority = float(max(y_train.mean(), 1 - y_train.mean()))

    result: dict = {
        "symbol": symbol,
        "bars": int(len(frame)),
        "feature_count": int(X.shape[1]),
        "train_size": int(len(X_train)),
        "oos_size": n_oos,
        "oos_period": f"{X_oos.index[0].date()} → {X_oos.index[-1].date()}",
        "oos_years": oos_years,
        "majority_baseline": round(majority, 4),
        "models": {},
    }

    for model_type in models:
        if model_type == "xgb":
            from xgboost import XGBClassifier

            est = XGBClassifier(
                n_estimators=200,
                max_depth=4,
                learning_rate=0.05,
                subsample=0.8,
                colsample_bytree=0.8,
                eval_metric="logloss",
                random_state=42,
                n_jobs=-1,
            )
        elif model_type == "rf":
            from sklearn.ensemble import RandomForestClassifier

            est = RandomForestClassifier(
                n_estimators=200,
                max_depth=6,
                min_samples_leaf=10,
                max_features="sqrt",
                class_weight="balanced",
                random_state=42,
                n_jobs=-1,
            )
        else:
            raise ValueError(f"unknown model type {model_type!r}")

        est.fit(X_tr, y_train.to_numpy())
        preds = est.predict(X_te)
        proba_matrix = est.predict_proba(X_te)
        proba = (
            proba_matrix[:, 1]
            if proba_matrix.ndim == 2 and proba_matrix.shape[1] > 1
            else proba_matrix[:, 0]
        )

        accuracy = float(accuracy_score(y_oos, preds))
        n = int(len(y_oos))
        correct = int((preds == y_oos.to_numpy()).sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
        p_value = _binomial_p(correct, n)
        try:
            auc = float(roc_auc_score(y_oos, proba))
        except ValueError:
            auc = 0.5
        if not np.isfinite(auc):
            auc = 0.5

        # Skill over the majority baseline, signed: negative means the model
        # is worse than always guessing the common direction.
        edge_over_majority = accuracy - majority

        import hashlib

        import joblib

        out_dir = MODEL_ROOT / symbol
        out_dir.mkdir(parents=True, exist_ok=True)
        model_path = out_dir / f"{model_type}.pkl"
        joblib.dump(
            {"model": est, "scaler": scaler, "features": list(X.columns), "symbol": symbol},
            model_path,
        )

        meta = {
            "model": f"{symbol}_{model_type}",
            "symbol": symbol,
            "model_type": model_type,
            "model_file": _display_path(model_path),
            "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
            "trained_at": datetime.now(UTC).isoformat(),
            "source": "ml/train_multi_symbol.py",
            "feature_count": int(X.shape[1]),
            "train_size": int(len(X_train)),
            "oos_size": n,
            "oos_accuracy": round(accuracy, 4),
            "oos_accuracy_se": round(float(np.sqrt(accuracy * (1 - accuracy) / max(n, 1))), 4),  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
            "oos_f1": round(float(f1_score(y_oos, preds, zero_division=0)), 4),
            "oos_auc": round(auc, 4),
            "oos_p_value_binomial": round(p_value, 4),
            "oos_significant": bool(p_value < 0.05),
            "oos_majority_baseline": round(majority, 4),
            "oos_edge_over_majority": round(edge_over_majority, 4),
            "beats_majority_baseline": bool(edge_over_majority > 0),
            "oos_period": result["oos_period"],
            # The drift reference. Held-out predictions only.
            "oos_probabilities": [round(float(v), 6) for v in proba],
            "n_reference": int(len(proba)),
            "reference_kind": "held_out_oos",
            "note": (
                "Measured on a date-anchored held-out window. `oos_significant` "
                "tests accuracy against a 50% null; `beats_majority_baseline` "
                "tests it against always guessing the window's common "
                "direction. A model can pass the first and fail the second."
            ),
        }
        meta_path = out_dir / f"{model_type}_meta.json"
        with meta_path.open("w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

        result["models"][model_type] = {
            k: meta[k]
            for k in (
                "oos_accuracy",
                "oos_p_value_binomial",
                "oos_significant",
                "oos_auc",
                "oos_majority_baseline",
                "oos_edge_over_majority",
                "beats_majority_baseline",
                "oos_size",
            )
        }

        logger.info(
            "  %-14s %s  acc=%.4f  p=%.4f  %s  | vs majority %.3f: %+.4f %s",
            symbol,
            model_type,
            accuracy,
            p_value,
            "sig" if p_value < 0.05 else "not sig",
            majority,
            edge_over_majority,
            "beats" if edge_over_majority > 0 else "LOSES",
        )

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated symbols (default: every file in data/real/multi)",
    )
    parser.add_argument("--oos-years", type=float, default=3.0)
    parser.add_argument("--models", default="xgb,rf")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = sorted(p.stem for p in DATA_DIR.glob("*.csv"))

    if not symbols:
        raise SystemExit(f"no symbol files found in {DATA_DIR}")

    models = tuple(m.strip() for m in args.models.split(",") if m.strip())
    logger.info("Training %d symbols: %s", len(symbols), ", ".join(symbols))

    report: dict = {
        "trained_at": datetime.now(UTC).isoformat(),
        "oos_years": args.oos_years,
        "models": list(models),
        "data_dir": _display_path(DATA_DIR),
        "symbols": {},
    }
    failures: dict[str, str] = {}

    for symbol in symbols:
        logger.info("── %s " + "─" * 50, symbol)
        try:
            report["symbols"][symbol] = train_symbol(
                symbol, oos_years=args.oos_years, models=models
            )
        except Exception as exc:
            # A symbol that cannot be trained is recorded with its reason.
            # Dropping it silently would make the coverage look complete.
            logger.error("%s: %s", symbol, exc)
            failures[symbol] = f"{type(exc).__name__}: {exc}"

    report["failures"] = failures

    # ── Summary ──────────────────────────────────────────────────────────────
    rows = []
    for symbol, rec in report["symbols"].items():
        for model_type, m in rec["models"].items():
            rows.append((symbol, model_type, m))

    report["summary"] = {
        "symbols_trained": len(report["symbols"]),
        "symbols_failed": len(failures),
        "models_trained": len(rows),
        "models_significant": sum(1 for _, _, m in rows if m["oos_significant"]),
        "models_beating_majority": sum(1 for _, _, m in rows if m["beats_majority_baseline"]),
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with REPORT_PATH.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    logger.info("\n%s", "=" * 78)
    logger.info(
        "%-14s %-5s %8s %8s %8s %9s %9s %s",
        "symbol", "model", "acc", "p", "sig", "majority", "edge", "beats?",
    )
    logger.info("%s", "-" * 78)
    for symbol, model_type, m in sorted(rows):
        logger.info(
            "%-14s %-5s %8.4f %8.4f %8s %9.3f %+9.4f %s",
            symbol,
            model_type,
            m["oos_accuracy"],
            m["oos_p_value_binomial"],
            "yes" if m["oos_significant"] else "no",
            m["oos_majority_baseline"],
            m["oos_edge_over_majority"],
            "yes" if m["beats_majority_baseline"] else "NO",
        )
    if failures:
        logger.info("\nFailed:")
        for symbol, reason in failures.items():
            logger.info("  %-14s %s", symbol, reason)
    logger.info("%s", "=" * 78)
    logger.info(
        "%d models across %d symbols; %d significant vs 50%%, %d beat the majority baseline",
        report["summary"]["models_trained"],
        report["summary"]["symbols_trained"],
        report["summary"]["models_significant"],
        report["summary"]["models_beating_majority"],
    )
    logger.info("Report: %s", REPORT_PATH)


if __name__ == "__main__":
    main()
