"""Write a measured drift reference for the hybrid ensemble.

``hybrid_ensemble`` is not a model with its own training loop — it blends the
XGBoost, LSTM and RL components, then optionally corrects the blend with a
Ridge meta-model. So it has no OOS probabilities of its own to record, and it
sat in every drift report as ``reference_insufficient``.

The fix is not to invent a reference. It is to run the components that *are*
trained over one common held-out window and record what the ensemble actually
outputs there. That is a real measurement of the deployed blend.

Components that are unavailable fall back to the ensemble's own weighted
average with the weight redistributed, exactly as it does at serving time —
``HybridEnsemblePredictor`` renormalises over the components it has. The
reference therefore describes the blend as it will actually run, and the
script records which components contributed so nobody mistakes a two-model
blend for a three-model one.

Usage
-----
    python ml/build_hybrid_reference.py --csv data/real/XAUUSD_lbma_daily.csv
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

MODEL_DIR = Path(__file__).resolve().parent / "saved_models"
META_PATH = MODEL_DIR / "hybrid_ensemble_meta.json"


def _oos_window(csv_path: str | None, oos_years: float):
    """Build the feature frame and return (train, oos) slices.

    Both slices come from the same builder the other trainers use, and the
    boundary is the same date cut, so the components' references and this one
    describe the same period.
    """
    from ml.advanced_features import build_advanced_features
    from ml.train_with_macro import load_gold_ohlcv_from_csv

    ohlcv = load_gold_ohlcv_from_csv(csv_path) if csv_path else None
    if ohlcv is None:
        raise ValueError("--csv is required: the hybrid reference is built on a pinned dataset")

    # Same builder as the serving layer and the LSTM trainer. Using a different
    # one gives the LSTM component a 103-wide matrix to score with a 100-wide
    # model, and the component silently drops out of the blend.
    X, y = build_advanced_features(
        ohlcv,
        macro_df=None,
        horizon=1,
        use_filtered_target=False,
        drop_unlabelled=False,
        min_move_atr=0.0,
    )
    y = y.dropna()
    X = X.loc[y.index]
    oos_rows = int(round(oos_years * 252))
    if oos_rows >= len(X):
        oos_rows = max(100, len(X) // 5)
    split = len(X) - oos_rows
    return X.iloc[:split], y.iloc[:split], X.iloc[split:], y.iloc[split:]


def _xgb_proba(X_train, y_train, X_oos) -> np.ndarray | None:
    """Score the OOS window with the trained xgb_macro artifact."""
    import joblib

    path = MODEL_DIR / "xgb_macro_oos.pkl"
    if not path.exists():
        logger.warning("xgb component missing at %s", path)
        return None
    # Routed through the integrity gate rather than `joblib.load`. This is a
    # pickle: what an ungated load permits is arbitrary code execution, not
    # merely a wrong number, and this module builds the hybrid drift reference —
    # a reference produced by an unverified artifact is not a reference.
    from ml import load_artifact

    loaded = load_artifact(path)
    if loaded.value is None:
        logger.warning(
            "xgb component refused by the integrity gate (%s): %s",
            loaded.status,
            loaded.reason,
        )
        return None
    model = loaded.value
    cols = getattr(model, "feature_names_in_", None)
    frame = X_oos
    if cols is not None:
        # xgb_macro is trained by train_with_macro.py on its own (103-column)
        # builder, so it will not see every column here. Reindexing to the
        # model's own columns and zero-filling the gaps is what the serving
        # path does; skipping the reindex instead would raise and drop the
        # component.
        missing = [c for c in cols if c not in X_oos.columns]
        if missing:
            logger.info("xgb component: %d/%d trained columns absent, zero-filled", len(missing), len(cols))
        frame = X_oos.reindex(columns=list(cols), fill_value=0.0)
    try:
        proba = model.predict_proba(frame)
        return np.asarray(proba[:, 1] if proba.ndim == 2 and proba.shape[1] > 1 else proba[:, 0])
    except Exception as exc:
        logger.warning("xgb component could not score the window: %s", exc)
        return None


def _lstm_proba(X_train, y_train, X_oos, seq_len: int = 60) -> np.ndarray | None:
    """Score the OOS window with the trained lstm_signal artifact."""
    path = MODEL_DIR / "lstm_signal.pt"
    if not path.exists():
        logger.warning("lstm component missing at %s", path)
        return None
    try:
        from research.pipeline.models_deep import DeepPredictor
        from sklearn.preprocessing import StandardScaler

        scaler = StandardScaler().fit(X_train.to_numpy(dtype=np.float64))
        oos_features = scaler.transform(X_oos.to_numpy(dtype=np.float64))

        windows = np.lib.stride_tricks.sliding_window_view(
            oos_features, window_shape=seq_len, axis=0
        )
        windows = np.transpose(windows, (0, 2, 1)).astype(np.float32)
        if len(windows) == 0:
            return None
        predictor = DeepPredictor.load(str(path))
        proba = np.asarray(predictor.predict_proba(windows), dtype=float).ravel()
        return proba
    except Exception as exc:
        logger.warning("lstm component could not score the window: %s", exc)
        return None


def build(csv_path: str, oos_years: float = 3.0) -> dict:
    X_train, y_train, X_oos, y_oos = _oos_window(csv_path, oos_years)
    logger.info("Window: train=%d oos=%d", len(X_train), len(X_oos))

    components: dict[str, np.ndarray] = {}
    p_xgb = _xgb_proba(X_train, y_train, X_oos)
    if p_xgb is not None:
        components["xgb"] = p_xgb
    p_lstm = _lstm_proba(X_train, y_train, X_oos)
    if p_lstm is not None:
        components["lstm"] = p_lstm

    if not components:
        raise RuntimeError(
            "no trained component could score the OOS window, so there is no "
            "measured ensemble output to record. Train xgb_macro and/or "
            "lstm_signal first. Writing a reference anyway would be fabrication."
        )

    # Align lengths: the LSTM consumes `seq_len - 1` rows to form its first
    # window, so the common support is the tail.
    common = min(len(v) for v in components.values())
    aligned = {k: np.asarray(v[-common:], dtype=float) for k, v in components.items()}

    # Blend with the ensemble's serving weights, renormalised over the
    # components that actually contributed.
    base_weights = {"xgb": 0.45, "lstm": 0.40, "rl": 0.15}
    total = sum(base_weights[k] for k in aligned)
    blended = np.zeros(common, dtype=float)
    for name, proba in aligned.items():
        blended += (base_weights[name] / total) * proba
    blended = np.clip(blended, 0.0, 1.0)

    y_aligned = y_oos.to_numpy()[-common:].astype(int)
    from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
    from scipy.stats import binomtest

    preds = (blended >= 0.5).astype(int)
    accuracy = float(accuracy_score(y_aligned, preds))
    f1 = float(f1_score(y_aligned, preds, zero_division=0))
    try:
        auc = float(roc_auc_score(y_aligned, blended))
    except ValueError:
        auc = 0.5
    n = len(y_aligned)
    k = int((preds == y_aligned).sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
    p_value = float(binomtest(k, n, p=0.5, alternative="greater").pvalue)

    logger.info(
        "Hybrid OOS  acc=%.3f  f1=%.3f  auc=%.3f  n=%d  p=%.4f  components=%s",
        accuracy,
        f1,
        auc,
        n,
        p_value,
        sorted(aligned),
    )

    oos_start = X_oos.index[0].date() if hasattr(X_oos.index[0], "date") else str(X_oos.index[0])
    oos_end = X_oos.index[-1].date() if hasattr(X_oos.index[-1], "date") else str(X_oos.index[-1])

    meta = {
        "model": "hybrid_ensemble",
        "reference_kind": "held_out_oos",
        "trained_at": datetime.now(UTC).isoformat(),
        "oos_probabilities": [round(float(v), 6) for v in blended],
        "n_reference": int(n),
        "oos_period": f"{oos_start} → {oos_end}",
        "oos_accuracy": round(accuracy, 4),
        "oos_f1": round(f1, 4),
        "oos_auc": round(auc, 4),
        "oos_p_value_binomial": round(p_value, 4),
        "oos_significant": bool(p_value < 0.05),
        "components_used": sorted(aligned),
        "effective_weights": {
            k: round(base_weights[k] / total, 4) for k in sorted(aligned)
        },
        "missing_components": sorted(set(base_weights) - set(aligned)),
        "source": "ml/build_hybrid_reference.py",
        "note": (
            "Measured output of the deployed blend over the held-out window. "
            "Weights are renormalised over the components that contributed; see "
            "`components_used`. Not a training-set reference."
        ),
    }
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with META_PATH.open("w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    logger.info("Wrote %s", META_PATH)
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--oos-years", type=float, default=3.0)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    meta = build(args.csv, args.oos_years)
    print(json.dumps({k: v for k, v in meta.items() if k != "oos_probabilities"}, indent=2))


if __name__ == "__main__":
    main()
