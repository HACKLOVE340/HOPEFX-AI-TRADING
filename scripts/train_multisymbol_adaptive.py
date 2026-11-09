#!/usr/bin/env python3
"""Purged multi-symbol walk-forward trainer for the adaptive Arena core.

The command defaults to the approved D1 exports and never falls back to
synthetic or unapproved data. It writes a staging candidate and a complete
walk-forward report. ``--register`` is explicit and only registers a staging
entry; this script never promotes a model.
"""

from __future__ import annotations

import os
import tempfile
import argparse
import csv
import gzip
import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.asymmetric_objective import measure_costs
from ml.calibration_metrics import calibration_report
from ml.multisymbol_adaptive import AdaptiveSpecialistEnsemble, CausalRegimeEncoder
from ml.oos_skill import oos_skill_metrics, skill_over_base_rate_check
from ml.symbol_universe import TRAINING_UNIVERSE

APPROVED_DIR = ROOT / "data" / "approved_sources" / "ohlcv"
FEATURES = (
    "ret_1",
    "ret_5",
    "momentum_10",
    "zscore_20",
    "distance_atr",
    "rsi_14",
    "vol_ratio_10_60",
    "atr_20",
    "regime_vol",
    "volume_z20",
    "liquidity_score",
    "entropy_20",
    "trend_state",
    "volatility_state",
    "liquidity_state",
    "correlation_state",
    "prior_shift_state",
)


def load_approved_panel(symbols: list[str], cutoff: str) -> tuple[pd.DataFrame, list[str]]:
    cutoff_ts = pd.Timestamp(cutoff, tz="UTC")
    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    for symbol in symbols:
        path = APPROVED_DIR / f"{symbol}_D1.csv.gz"
        if not path.exists():
            missing.append(symbol)
            continue
        with gzip.open(path, "rt", newline="") as fh:
            for row in csv.DictReader(fh):
                ts = pd.Timestamp(row["timestamp_utc"], tz="UTC")
                if ts <= cutoff_ts:
                    rows.append(
                        {
                            "symbol": symbol,
                            "timestamp": ts,
                            "open": float(row["open"]),
                            "close": float(row["close"]),
                            "high": float(row["high"]),
                            "low": float(row["low"]),
                            "volume": float(row.get("volume") or 0.0),
                        }
                    )
    if not rows:
        raise RuntimeError("no approved symbol rows available")
    panel = pd.DataFrame(rows).sort_values(["symbol", "timestamp"], kind="mergesort").reset_index(drop=True)
    if panel.duplicated(["symbol", "timestamp"]).any():
        raise RuntimeError("approved panel contains duplicate symbol/timestamp rows")
    return panel, missing


def build_features(
    panel: pd.DataFrame, horizon: int, feature_set: str = "baseline"
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    if feature_set == "macro_institutional":
        return build_macro_institutional_features(panel, horizon)
    if feature_set != "baseline":
        raise ValueError(f"unknown feature set: {feature_set}")
    work = panel.copy()
    grouped = work.groupby("symbol", sort=False)
    close = work["close"]
    ret = grouped["close"].pct_change()
    work["y"] = grouped["close"].shift(-horizon).gt(close).astype(float)
    work.loc[grouped.tail(horizon).index, "y"] = np.nan
    work["ret_1"] = ret
    work["ret_5"] = grouped["close"].pct_change(5)
    work["momentum_10"] = grouped["close"].pct_change(10)
    mean20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=5).mean())
    std20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=5).std())
    work["zscore_20"] = (close - mean20) / std20.replace(0, np.nan)
    range20 = grouped["high"].transform(lambda s: s.rolling(20, min_periods=5).mean()) - grouped["low"].transform(
        lambda s: s.rolling(20, min_periods=5).mean()
    )
    work["atr_20"] = range20 / close.replace(0, np.nan)
    work["distance_atr"] = (close - mean20) / (close * work["atr_20"].replace(0, np.nan))
    work["rsi_14"] = grouped["close"].transform(lambda s: s.pct_change().rolling(14, min_periods=5).mean())
    short_vol = grouped["close"].transform(lambda s: s.pct_change().rolling(10, min_periods=5).std())
    long_vol = grouped["close"].transform(lambda s: s.pct_change().rolling(60, min_periods=10).std())
    work["vol_ratio_10_60"] = short_vol / long_vol.replace(0, np.nan)
    work["entropy_20"] = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=5).std())

    regime_input = work[["symbol", "timestamp", "close", "high", "low", "volume"]]
    encoder = CausalRegimeEncoder().fit(regime_input, y=work["y"])
    regime = encoder.transform(regime_input, y=work["y"])
    for col in regime.columns:
        if col != "regime_code":
            work[col] = pd.to_numeric(regime[col], errors="coerce")
    # Stable aliases consumed by the specialist feature contract.
    work["regime_vol"] = work["volatility_score"]
    work["volume_z20"] = work["liquidity_score"]
    work["regime_code"] = regime["regime_code"].astype(str)
    X = work[list(FEATURES)].replace([np.inf, -np.inf], np.nan)
    y = work["y"]
    valid = X.notna().all(axis=1) & y.notna()
    return X.loc[valid].copy(), y.loc[valid].astype(int).copy(), regime.loc[valid].copy()


def build_macro_institutional_features(
    panel: pd.DataFrame, horizon: int
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    """Build an alternative feature set from local macro CSVs and OHLCV proxies.

    ``features_extended`` computes order-flow and institutional features from
    bar data (buy/sell pressure, delta, VWAP stack, absorption and divergence).
    Macro history is loaded only from the repository's local CSV cache; no
    network fallback is permitted in this experiment. Target labels are rebuilt
    here from the same raw close series as the baseline path.
    """
    from ml.features_extended import build_extended_features
    from ml.macro_features import _load_macro_from_csv

    work = panel.sort_values(["symbol", "timestamp"], kind="mergesort").copy()
    grouped = work.groupby("symbol", sort=False)
    work["y"] = grouped["close"].shift(-horizon).gt(work["close"]).astype(float)
    work.loc[grouped.tail(horizon).index, "y"] = np.nan
    regime_input = work[["symbol", "timestamp", "close", "high", "low", "volume"]]
    encoder = CausalRegimeEncoder().fit(regime_input, y=work["y"])
    regime_all = encoder.transform(regime_input, y=work["y"])
    start = work["timestamp"].min().to_pydatetime()
    end = work["timestamp"].max().to_pydatetime()
    macro = _load_macro_from_csv(start, end)
    if macro.empty:
        raise RuntimeError("macro_institutional feature set requires non-empty local macro CSV history")

    macro_prefixes = ("macro_", "of_", "inst_")
    matrices: list[pd.DataFrame] = []
    labels: list[pd.Series] = []
    row_ids: list[int] = []
    for symbol, group in work.groupby("symbol", sort=False):
        local = group.set_index("timestamp")[["open", "high", "low", "close", "volume"]].sort_index()
        extended, _ = build_extended_features(
            local,
            macro_df=macro,
            horizon=horizon,
            use_filtered_target=False,
            smoke=True,
            drop_unlabelled=True,
        )
        selected = [c for c in extended.columns if c.startswith(macro_prefixes)]
        if not selected:
            raise RuntimeError(f"no macro/order-flow/institutional columns were produced for {symbol}")
        extended = extended.loc[:, selected].replace([np.inf, -np.inf], np.nan).fillna(0.0)
        timestamp_to_row = {
            pd.Timestamp(ts): int(idx) for idx, ts in zip(group.index, group["timestamp"], strict=False)
        }
        ids = [timestamp_to_row.get(pd.Timestamp(ts)) for ts in extended.index]
        keep = [i is not None for i in ids]
        ids = [i for i, ok in zip(ids, keep, strict=False) if ok]
        extended = extended.iloc[np.flatnonzero(keep)]
        matrices.append(extended.reset_index(drop=True))
        row_ids.extend(ids)
        labels.append(work.loc[ids, "y"].reset_index(drop=True))

    X = pd.concat(matrices, ignore_index=True)
    y = pd.concat(labels, ignore_index=True)
    X.index = pd.Index(row_ids)
    y.index = pd.Index(row_ids)
    valid = X.notna().all(axis=1) & y.notna()
    return X.loc[valid].copy(), y.loc[valid].astype(int).copy(), regime_all.loc[X.loc[valid].index].copy()


def _calibration_tail(rows: pd.DataFrame, fraction: float, *, min_rows: int = 30, max_share: float = 0.5) -> pd.Index:
    """The chronological calibration tail, sized PER SYMBOL.

    This was `groupby(...).tail(max(30, int(fraction * len(train_frame))))`, where
    `train_frame` is every symbol's rows pooled. On a panel whose symbols start in
    different decades — gold in 1999, BTCUSD in 2019 — the pooled tail is longer
    than a late-listed symbol's entire history, so that symbol is consumed whole
    by the calibration set and contributes nothing to the fit. Measured on this
    repo's panel: BTCUSD and ETHUSD kept 10 rows each for fitting in the last
    fold while XAUUSD kept 4,348, and the archived per-symbol crypto results were
    produced by a model that had barely seen crypto.

    Sized per symbol, floored at `min_rows`, and capped at `max_share` of that
    symbol's rows so a short history still contributes a fit.
    """
    if not 0 < fraction < 1:
        raise ValueError("calibration fraction must be between 0 and 1")
    if max_share <= 0 or max_share >= 1:
        raise ValueError("max_share must be between 0 and 1")
    picks: list = []
    for _, frame in rows.groupby("symbol", sort=False):
        share = min(int(fraction * len(frame)), int(max_share * len(frame)))
        size = max(min_rows, share)
        size = min(size, len(frame))
        picks.extend(frame.tail(size).index.tolist())
    return pd.Index(picks)


def _purge_tail(rows: pd.DataFrame, horizon: int) -> pd.DataFrame:
    if horizon <= 0:
        return rows
    reverse_rank = rows.groupby("symbol", sort=False).cumcount(ascending=False)
    return rows.loc[reverse_rank >= horizon]


def _fit_calibrators(raw_p: np.ndarray, y: pd.Series, symbols: pd.Series, regimes: pd.Series) -> dict[str, Any]:
    maps: dict[str, Any] = {"global": None, "symbol": {}, "regime": {}}

    def fit(values: np.ndarray, labels: np.ndarray):
        if len(values) < 30 or len(np.unique(labels)) < 2:
            return None
        model = IsotonicRegression(out_of_bounds="clip")
        model.fit(values, labels)
        return model

    maps["global"] = fit(raw_p, y.to_numpy())
    for symbol in symbols.astype(str).unique():
        mask = symbols.astype(str).to_numpy() == symbol
        cal = fit(raw_p[mask], y.to_numpy()[mask])
        if cal is not None:
            maps["symbol"][symbol] = cal
    for regime in regimes.astype(str).unique():
        mask = regimes.astype(str).to_numpy() == regime
        cal = fit(raw_p[mask], y.to_numpy()[mask])
        if cal is not None:
            maps["regime"][regime] = cal
    return maps


def _apply_calibrators(raw_p: np.ndarray, symbols: pd.Series, regimes: pd.Series, maps: dict[str, Any]) -> np.ndarray:
    out = np.asarray(raw_p, dtype=float).copy()
    for i, (symbol, regime) in enumerate(zip(symbols.astype(str), regimes.astype(str), strict=False)):
        cal = maps["regime"].get(regime) or maps["symbol"].get(symbol) or maps["global"]
        if cal is not None:
            out[i] = float(cal.predict([out[i]])[0])
    return np.clip(out, 0.0, 1.0)


def _metrics(rows: pd.DataFrame, *, key: str, min_calibration: int = 30) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for value, group in rows.groupby(key, sort=True):
        y = group.y.to_numpy(dtype=int)
        p = group.prob_up.to_numpy(dtype=float)
        pred = (p >= 0.5).astype(int)
        entry = oos_skill_metrics(y, p, preds=pred, block_len=5, n_boot=250)
        cal = calibration_report(p, y, min_samples=min_calibration)
        entry["calibration"] = None if cal is None else cal.as_dict()
        result[str(value)] = entry
    return result


def _fold_costs(panel: pd.DataFrame, fit_index: pd.Index) -> dict[str, dict[str, Any]]:
    """Measure each symbol's two directional costs on this fold's FIT window.

    The fit window and nothing later: a cost measured on the test window is the
    same defect as a feature computed from it. The ratio is what the decision
    rule reads, so a missing side or a one-directional window is reported in the
    rationale rather than quietly defaulted.
    """
    window = panel.loc[fit_index]
    costs: dict[str, dict[str, Any]] = {}
    for symbol, frame in window.groupby("symbol", sort=True):
        returns = frame.sort_values("timestamp")["close"].astype(float).pct_change()
        measured = measure_costs(returns, symbol=str(symbol))
        costs[str(symbol)] = measured.as_dict
    return costs


def _cost_threshold_view(rows: pd.DataFrame) -> dict[str, Any]:
    """Score the SAME probabilities at 0.5 and at each row's own break-even.

    `rows` carries `y`, `prob_up` and `cost_false_long` (the measured ratio for
    that row's symbol on that row's fold). Both thresholds are reported side by
    side because they can disagree in opposite directions: the ensemble gained
    2.1 points by moving off 0.5 and still sat under the always-majority
    baseline, which a single number could not have said.
    """
    missing = {"y", "prob_up", "cost_false_long"} - set(rows.columns)
    if missing:
        raise ValueError(f"cost-threshold view needs {sorted(missing)}; got {list(rows.columns)}")

    y = rows.y.to_numpy(dtype=int)
    p = rows.prob_up.to_numpy(dtype=float)
    ratio = rows.cost_false_long.to_numpy(dtype=float)
    if not np.all(np.isfinite(ratio)) or np.any(ratio <= 0):
        raise ValueError("cost_false_long must be finite and positive on every row")

    # `measure_costs` normalises false_short to 1.0, so the break-even is
    # ratio / (ratio + 1) row by row — the same formula as DirectionalCosts.
    threshold = ratio / (ratio + 1.0)

    def _summarise(yy: np.ndarray, pp: np.ndarray, th: np.ndarray) -> dict[str, Any]:
        at_half = (pp >= 0.5).astype(int)
        at_cost = (pp >= th).astype(int)
        base = float(max(yy.mean(), 1.0 - yy.mean()))
        acc_half = float(np.mean(at_half == yy))
        acc_cost = float(np.mean(at_cost == yy))
        return {
            "n": int(yy.size),
            "measured_false_long_ratio": float(np.mean(th / (1.0 - th))),
            "threshold_mean": float(np.mean(th)),
            "accuracy_at_0_5": acc_half,
            "accuracy_at_cost_threshold": acc_cost,
            "majority_baseline_accuracy": base,
            "delta_at_0_5": acc_half - base,
            "delta_at_cost_threshold": acc_cost - base,
            "predicted_up_rate_at_0_5": float(np.mean(at_half)),
            "predicted_up_rate_at_cost_threshold": float(np.mean(at_cost)),
            "beats_majority_at_0_5": bool(acc_half > base),
            "beats_majority_at_cost_threshold": bool(acc_cost > base),
        }

    view: dict[str, Any] = {
        "basis": (
            "false_long measured per symbol on each fold's fit window from close-to-close returns, "
            "false_short normalised to 1.0, break-even P(up) = ratio / (ratio + 1)"
        ),
        "pooled": _summarise(y, p, threshold),
        "per_symbol": {},
    }
    for symbol in sorted(rows.symbol.astype(str).unique()):
        mask = (rows.symbol.astype(str) == symbol).to_numpy()
        view["per_symbol"][symbol] = _summarise(y[mask], p[mask], threshold[mask])
    return view


def run(args: argparse.Namespace) -> dict[str, Any]:
    requested = [s.strip().replace("_", "") for s in args.symbols.split(",") if s.strip()]
    panel, missing = load_approved_panel(requested, args.cutoff)
    X, y, regime = build_features(panel, args.horizon, feature_set=args.feature_set)
    meta = panel.loc[X.index, ["symbol", "timestamp"]].copy()
    dates = np.array(sorted(meta.timestamp.unique()))
    if len(dates) < args.splits + 1:
        raise RuntimeError("not enough common dates for requested walk-forward folds")
    test_blocks = np.array_split(dates[1:], args.splits)
    fold_rows: list[pd.DataFrame] = []
    fold_reports: list[dict[str, Any]] = []
    fold_cost_reports: list[dict[str, Any]] = []
    for fold, block in enumerate(test_blocks, start=1):
        if len(block) == 0:
            continue
        test_start, test_end = pd.Timestamp(block[0]), pd.Timestamp(block[-1])
        train_mask = meta.timestamp < test_start
        test_mask = meta.timestamp.between(test_start, test_end)
        train_idx = meta.index[train_mask]
        test_idx = meta.index[test_mask]
        train_idx = _purge_tail(meta.loc[train_idx].assign(row_index=train_idx), args.horizon)["row_index"].to_numpy()
        if len(train_idx) < 200 or len(test_idx) < 50:
            continue
        train_frame = meta.loc[train_idx]
        # Reserve a chronological calibration tail per symbol and leave a full
        # horizon embargo between fit and calibration.
        cal_idx = _calibration_tail(train_frame, args.calibration_fraction)
        cal_idx = _purge_tail(train_frame.loc[cal_idx], args.horizon).index
        fit_idx = train_frame.index.difference(cal_idx)
        if len(fit_idx) < 100 or len(cal_idx) < 30:
            continue
        ensemble = AdaptiveSpecialistEnsemble().fit(X.loc[fit_idx], y.loc[fit_idx], regime=regime.loc[fit_idx])
        cal_raw = ensemble.predict_proba(X.loc[cal_idx], regime=regime.loc[cal_idx])[:, 1]
        maps = _fit_calibrators(
            cal_raw, y.loc[cal_idx], meta.loc[cal_idx, "symbol"], regime.loc[cal_idx, "regime_code"]
        )
        test_raw = ensemble.predict_proba(X.loc[test_idx], regime=regime.loc[test_idx])[:, 1]
        test_p = _apply_calibrators(test_raw, meta.loc[test_idx, "symbol"], regime.loc[test_idx, "regime_code"], maps)
        rows = meta.loc[test_idx].copy()
        rows["y"] = y.loc[test_idx].to_numpy()
        rows["prob_up"] = test_p
        rows["regime_code"] = regime.loc[test_idx, "regime_code"].to_numpy()
        # Costs come from the fit window only, and travel with the row so the
        # threshold a decision used is recoverable from the persisted scores.
        measured = _fold_costs(panel, fit_idx)
        ratios = {symbol: entry["false_long"] for symbol, entry in measured.items()}
        # A symbol with no rows in the fit window has no measured ratio. Its rows
        # fall back to symmetric costs — priced as if the two mistakes were equal,
        # which is the assumption the gate already makes — and are named, so the
        # report cannot read as though every symbol was measured.
        unmeasured = sorted(set(rows.symbol.astype(str)) - set(ratios))
        rows["cost_false_long"] = rows.symbol.astype(str).map(ratios).astype(float).fillna(1.0)
        rows["fold"] = fold
        fold_cost_reports.append({"fold": fold, "costs": measured, "unmeasured_symbols_symmetric_fallback": unmeasured})
        fold_rows.append(rows)
        fold_reports.append(
            {
                "fold": fold,
                "train_n": int(len(fit_idx)),
                "calibration_n": int(len(cal_idx)),
                "test_n": int(len(test_idx)),
                "test_start": str(test_start.date()),
                "test_end": str(test_end.date()),
            }
        )
    if not fold_rows:
        raise RuntimeError("no valid walk-forward folds were produced")
    # NaN-safe: concat of identically-shaped fold frames; no outer join.
    predictions = pd.concat(fold_rows, ignore_index=True).sort_values(
        ["timestamp", "symbol"]
    )  # healer: ignore (nan_leak)
    pooled = oos_skill_metrics(predictions.y, predictions.prob_up, block_len=args.horizon, n_boot=500)
    pooled["calibration"] = (
        None
        if (cal := calibration_report(predictions.prob_up, predictions.y, min_samples=100)) is None
        else cal.as_dict()
    )
    report = {
        "schema_version": 1,
        "status": "evaluated_not_promoted",
        "protocol": "purged expanding multi-symbol walk-forward; symbol/regime isotonic calibration fit only on mature calibration tails",
        "feature_set": args.feature_set,
        "requested_symbols": requested,
        "trained_symbols": sorted(predictions.symbol.unique().tolist()),
        "missing_approved_exports": missing,
        "configured_training_universe": list(TRAINING_UNIVERSE),
        "cutoff": args.cutoff,
        "horizon": args.horizon,
        "folds": fold_reports,
        "pooled": pooled,
        "per_symbol": _metrics(predictions, key="symbol"),
        "per_regime": _metrics(predictions, key="regime_code"),
        "gate_evaluation": skill_over_base_rate_check(pooled),
        "promotion_decision": "blocked: evidence is walk-forward/staged only; no automatic promotion",
        # The promotion gate asks one question at one threshold. This answers the
        # same question at each market's measured break-even as well, so a
        # candidate cannot look better than it is by choosing where to stand.
        "cost_threshold_view": _cost_threshold_view(predictions),
        "costs_per_fold": fold_cost_reports,
    }
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    artifact = out / "adaptive_multisymbol_bundle.joblib"
    final_ensemble = AdaptiveSpecialistEnsemble().fit(X, y, regime=regime)
    encoder = CausalRegimeEncoder().fit(
        panel.loc[X.index, ["symbol", "timestamp", "close", "high", "low", "volume"]], y=y
    )
    joblib.dump(
        {
            "encoder": encoder,
            "ensemble": final_ensemble,
            "features": list(X.columns),
            "symbols": requested,
            "horizon": args.horizon,
        },
        artifact,
    )
    report["artifact"] = str(artifact)
    # Persist the OOS scores so the cost-threshold view can be re-derived from
    # what was actually predicted, rather than taken on trust from this report.
    scores = out / "oos_predictions.csv.gz"
    with gzip.open(scores, "wt", newline="") as fh:
        predictions.to_csv(fh, index=False, float_format="%.6f")
    report["oos_predictions"] = str(scores)
    (out / "walk_forward_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    if args.register:
        from ml.model_registry import ModelRegistry

        registry = ModelRegistry(Path(args.registry_path))
        name = args.model_name
        registry.register(
            name=name,
            file_path=artifact,
            oos_accuracy=pooled["oos_accuracy"],
            oos_auc=pooled["oos_auc"] or 0.0,
            oos_p_value=pooled["oos_p_value_vs_majority"],
            sharpe_gate_passed=False,
            n_trades=0,
            feature_count=len(FEATURES),
            notes="Adaptive multi-symbol staging candidate; never auto-promoted",
            data_end=args.cutoff,
            oos_majority_baseline_accuracy=pooled["oos_majority_baseline_accuracy"],
            oos_auc_ci_low=pooled["oos_auc_ci_low"],
            oos_balanced_accuracy=pooled["oos_balanced_accuracy"],
            oos_base_rate=pooled["oos_base_rate"],
            symbols=requested,
            timeframe_s=86400,
            target_horizon_bars=args.horizon,
        )
        report["registry"] = {"path": str(args.registry_path), "registered_staging_name": name, "promoted": False}
        (out / "walk_forward_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", default="AUDUSD,BTCUSD,ETHUSD,EURUSD,GBPUSD,USDCHF,USDJPY,XAUUSD")
    parser.add_argument("--cutoff", default="2026-10-30")
    parser.add_argument("--horizon", type=int, default=10)
    parser.add_argument("--feature-set", choices=("baseline", "macro_institutional"), default="baseline")
    parser.add_argument("--splits", type=int, default=4)
    parser.add_argument("--calibration-fraction", type=float, default=0.20)
    parser.add_argument("--output-dir", default=os.path.join(tempfile.gettempdir(), "arena-multisymbol-adaptive"))
    parser.add_argument("--register", action="store_true")
    parser.add_argument(
        "--registry-path", default=os.path.join(tempfile.gettempdir(), "arena-multisymbol-registry.json")
    )
    parser.add_argument("--model-name", default="adaptive_multisymbol_staging")
    args = parser.parse_args()
    report = run(args)
    print(
        json.dumps(
            {
                "status": report["status"],
                "trained_symbols": report["trained_symbols"],
                "missing": report["missing_approved_exports"],
                "pooled": report["pooled"],
                "gate": report["gate_evaluation"],
            },
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
