"""Train the LSTM signal layer on real gold history.

``ml/lstm_signal_layer.py`` has always been inference-only: it loads a
``DeepPredictor`` from disk and abstains if there is nothing there. Nothing
ever wrote that file, so ``lstm_signal`` sat in every drift report as
``reference_insufficient`` and in ``training_manager`` as a model whose
training implementation did not exist.

The trainer was the missing piece, not the model — ``DeepPredictor`` already
does the work (sequences, early stopping, class weighting, serialisation).
This module joins it to the same data, target convention and held-out split
the other trainers use, so all six monitored models can be measured against a
reference drawn from the same window.

Usage
-----
    python ml/train_lstm_signal.py --csv data/real/XAUUSD_lbma_daily.csv \\
        --oos-years 3 --epochs 25

Writes ``ml/saved_models/lstm_signal.pt`` (what the signal layer loads) and
``ml/saved_models/lstm_signal_meta.json`` (the drift reference).

The filename here used to be documented as ``.pkl`` while the code wrote
``.pt``. Only one of those is true, and a reader who believed the docstring
would look for a file that has never existed — the same "trained a model the
serving layer cannot find" failure the comment below records.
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

# Run as a script (`python ml/train_lstm_signal.py`) the repo root is not on
# sys.path, so `import ml.*` fails. The sibling trainers are always imported
# as a package, never as a bare script, so this is the only place that needs it.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

logger = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parent / "saved_models"
# `.pt`, not `.pkl`: DeepPredictor.save() uses torch.save, and
# ml/lstm_signal_layer.py defaults LSTM_MODEL_PATH to this exact filename. A
# `.pkl` here trained a model that the serving layer would never find, which
# looks identical to "the model was never trained".
MODEL_PATH = MODEL_DIR / "lstm_signal.pt"
META_PATH = MODEL_DIR / "lstm_signal_meta.json"

#: The signal layer at inference builds this same look-back.
DEFAULT_SEQ_LEN = 60


def load_daily_bars(csv_path: str | None) -> pd.DataFrame:
    """Load daily bars, tolerating a close-only (single-fix) source.

    Delegates to the shared loader so the LSTM trains on exactly the frame the
    gradient-boosted trainers do, including the close-only label handling and
    the plausibility gate.
    """
    if csv_path:
        from ml.train_with_macro import load_gold_ohlcv_from_csv

        return load_gold_ohlcv_from_csv(csv_path)

    from ml.train_with_macro import fetch_gold_ohlcv

    return fetch_gold_ohlcv("GC=F", 50)


def build_sequences(
    features: np.ndarray, labels: np.ndarray, seq_len: int
) -> tuple[np.ndarray, np.ndarray]:
    """Stack ``seq_len`` consecutive feature rows per sample.

    Sample i covers rows ``[i, i + seq_len)`` and takes the label of the last
    row in that window — the label is already forward-looking (built from
    close-to-close straddle, see ``ml/advanced_features.py``), so no extra
    shift is applied here. Shifting again would leak the bar being predicted.
    """
    if len(features) <= seq_len:
        return np.empty((0, seq_len, features.shape[1])), np.empty((0,))

    windows = np.lib.stride_tricks.sliding_window_view(
        features, window_shape=seq_len, axis=0
    )
    # sliding_window_view yields (n - seq_len + 1, n_features, seq_len)
    windows = np.transpose(windows, (0, 2, 1))
    aligned_labels = labels[seq_len - 1 :]
    n = min(len(windows), len(aligned_labels))
    return windows[:n].astype(np.float32), aligned_labels[:n].astype(np.float32)


def train(
    csv_path: str | None = None,
    oos_years: float = 3.0,
    seq_len: int = DEFAULT_SEQ_LEN,
    epochs: int = 25,
    architecture: str = "lstm",
) -> dict:
    """Train, evaluate on a held-out window, and write model + reference."""
    ohlcv = load_daily_bars(csv_path)
    if len(ohlcv) < seq_len * 4:
        raise ValueError(
            f"need at least {seq_len * 4} bars to train a {seq_len}-step sequence "
            f"model; got {len(ohlcv)}"
        )

    # The feature builder is the one the SERVING layer uses, not merely "one of
    # the project's builders". ml/lstm_signal_layer._build_sequence calls
    # build_advanced_features and feeds the result straight into the network,
    # so the network's input width is fixed by that function's column count.
    #
    # Training on train_with_macro.build_features instead produced a model with
    # 103 input features that the layer then asked to score a 100-wide matrix.
    # It raised inside predict(), the layer caught it, and returned
    # `inference_failed` — a correctly trained, correctly saved artifact that
    # could never produce a signal. A model that loads but cannot score is
    # worse than one that is absent, because "is_available()" is True.
    from ml.advanced_features import build_advanced_features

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
    logger.info("Feature matrix: %d rows × %d columns", *X.shape)

    # Verify the width against the serving path rather than assuming it. The
    # layer builds its own sequence from the same function; running both on one
    # slice of this data and comparing shapes catches a divergence here, at
    # training time, with a message that names the cause — instead of at
    # inference with an opaque "inference_failed" after is_available() said yes.
    # The width comes from the serving layer's own feature builder. Calling
    # `_build_sequence` here would be a question about a LOADED serving layer —
    # and since the preprocessing contract was added, an unloaded layer correctly
    # refuses (no scaler -> no transform), which would abort training for a
    # reason that has nothing to do with this check. Ask the narrow question.
    from ml.lstm_signal_layer import _serving_feature_width

    serving_width = _serving_feature_width(
        ohlcv.tail(seq_len * 2), None, seq_len
    )
    if serving_width is None:
        raise RuntimeError(
            "the serving layer's feature builder could not produce a sequence from "
            "this data, so a model trained here could not be scored by it either"
        )
    if serving_width != X.shape[1]:
        raise RuntimeError(
            f"feature-width mismatch: training matrix has {X.shape[1]} columns "
            f"but the serving layer builds {serving_width}. The model would load "
            "and then fail every prediction with 'inference_failed'. Both sides "
            "must call ml.advanced_features.build_advanced_features."
        )
    logger.info("Serving layer width verified: %d features", serving_width)

    if y.nunique() < 2:
        raise ValueError(
            "target has a single class; training would report perfect accuracy on "
            "one label. Check the source is not a close-only series being labelled "
            "from its own open."
        )

    # Scale before windowing: the scaler is fit on the training portion only,
    # so the held-out window never influences its mean or variance.
    oos_rows = int(round(oos_years * 252))
    if oos_rows >= len(X) - seq_len * 2:
        oos_rows = max(seq_len, len(X) // 5)
        logger.warning("OOS window shortened to %d bars", oos_rows)

    split = len(X) - oos_rows
    X_train_raw, y_train_all = X.iloc[:split], y.iloc[:split]
    X_oos_raw, y_oos_all = X.iloc[split:], y.iloc[split:]

    from sklearn.preprocessing import StandardScaler

    scaler = StandardScaler().fit(X_train_raw.to_numpy(dtype=np.float64))
    # Feature order is part of the contract: the scaler's mean_ vector is
    # positional, so serving must present columns in exactly this order.
    feature_names = [str(c) for c in X_train_raw.columns]
    train_features = scaler.transform(X_train_raw.to_numpy(dtype=np.float64))
    oos_features = scaler.transform(X_oos_raw.to_numpy(dtype=np.float64))

    X_tr, y_tr = build_sequences(train_features, y_train_all.to_numpy(), seq_len)
    X_te, y_te = build_sequences(
        np.vstack([train_features[-seq_len:], oos_features]),
        np.concatenate([y_train_all.to_numpy()[-seq_len:], y_oos_all.to_numpy()]),
        seq_len,
    )
    logger.info("Sequences: train=%d oos=%d", len(X_tr), len(X_te))
    if len(X_tr) < 200 or len(X_te) < 100:
        raise ValueError(
            f"not enough sequences (train={len(X_tr)}, oos={len(X_te)}); "
            "shorten --seq-len or provide more history"
        )

    from research.pipeline.models_deep import DeepPredictor

    predictor = DeepPredictor(
        architecture=architecture,
        n_features=X_tr.shape[2],
        seq_len=seq_len,
        task="binary",
        device="auto",
        max_epochs=epochs,
        patience=5,
        batch_size=64,
    )

    # Reserve the last slice of the training window for early stopping.
    val_cut = int(len(X_tr) * 0.85)
    history = predictor.fit(
        X_tr[:val_cut], y_tr[:val_cut], X_val=X_tr[val_cut:], y_val=y_tr[val_cut:]
    )

    proba = np.asarray(predictor.predict_proba(X_te), dtype=float).ravel()
    preds = (proba >= 0.5).astype(int)
    y_true = y_te.astype(int)

    from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
    from scipy.stats import binomtest

    accuracy = float(accuracy_score(y_true, preds))
    f1 = float(f1_score(y_true, preds, zero_division=0))
    try:
        auc = float(roc_auc_score(y_true, proba))
    except ValueError:
        auc = 0.5
    n = len(y_true)
    k = int((preds == y_true).sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
    p_value = float(binomtest(k, n, p=0.5, alternative="greater").pvalue)
    se = float(np.sqrt(max(accuracy * (1 - accuracy), 0.0) / max(n, 1)))  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison

    logger.info(
        "LSTM OOS  acc=%.3f±%.3f  f1=%.3f  auc=%.3f  n=%d  p=%.4f  significant=%s",
        accuracy,
        se,
        f1,
        auc,
        n,
        p_value,
        p_value < 0.05,
    )

    # The scaler is part of the artifact. Without this the checkpoint carries
    # weights only, and the serving layer — which never scaled — feeds the
    # network raw features while these weights were trained on scaled ones.
    predictor.scaler = scaler
    predictor.feature_names = feature_names

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    predictor.save(MODEL_PATH)

    # Prove save→reload→predict parity NOW, on the artifact just written, rather
    # than trusting that the two paths agree. This is the assertion the whole
    # contract exists for: a reloaded checkpoint must reproduce the in-memory
    # probabilities exactly, through the same `transform` the serving layer uses.
    try:
        # Register the artifact we just wrote BEFORE reloading it. The loader is
        # fail-closed: an unlisted artifact, or one whose bytes differ from the
        # baseline, is refused. A retrain legitimately changes the bytes, so the
        # trainer is the one place allowed to update the record — and it does so
        # only for the file it produced, in the directory it wrote to.
        from ml import _record_checksums

        _record_checksums(MODEL_PATH.parent)

        from research.pipeline.models_deep import DeepPredictor as _DP

        reloaded = _DP.load(str(MODEL_PATH))
        probe = X_te[: min(64, len(X_te))]
        before = np.asarray(predictor.predict_proba(probe), dtype=float).ravel()
        after = np.asarray(reloaded.predict_proba(probe), dtype=float).ravel()
        if before.shape != after.shape or not np.allclose(before, after, atol=1e-6):
            raise RuntimeError(
                "save→reload→predict parity FAILED: the reloaded checkpoint does not "
                "reproduce the in-memory model's probabilities, so the artifact cannot "
                "be trusted to serve what was evaluated"
            )
        probe_raw = X_oos_raw.to_numpy(dtype=np.float64)[: min(64, len(X_oos_raw))]
        scaled = reloaded.transform(probe_raw)
        if not np.allclose(scaled, scaler.transform(probe_raw), atol=1e-5):
            raise RuntimeError(
                "the reloaded preprocessing does not reproduce the trainer's scaling"
            )
        logger.info(
            "Parity OK: reloaded checkpoint reproduces probabilities (max |Δ| = %.2e) "
            "and preprocessing",
            float(np.max(np.abs(before - after))) if before.size else 0.0,
        )
    except Exception:
        # A checkpoint that cannot be reloaded must not be left in place looking
        # like a servable artifact.
        MODEL_PATH.unlink(missing_ok=True)
        raise

    oos_start = X_oos_raw.index[0].date() if hasattr(X_oos_raw.index[0], "date") else str(X_oos_raw.index[0])
    oos_end = X_oos_raw.index[-1].date() if hasattr(X_oos_raw.index[-1], "date") else str(X_oos_raw.index[-1])

    meta = {
        "model": "lstm_signal",
        "model_file": MODEL_PATH.name,
        "architecture": architecture,
        "trained_at": datetime.now(UTC).isoformat(),
        "seq_len": seq_len,
        "n_features": int(X_tr.shape[2]),
        # The sidecar declares the same preprocessing contract as the checkpoint,
        # so a drift reference can be bound to the artifact that produced it
        # without opening the .pt. `feature_count` was null here, which is what
        # made the reference unbindable at runtime.
        "feature_count": int(X_tr.shape[2]),
        "checkpoint_format": int(getattr(predictor, "checkpoint_format", 2)),
        "scaled": True,
        "feature_names": feature_names,
        "model_sha256": __import__("hashlib").sha256(MODEL_PATH.read_bytes()).hexdigest(),
        "train_size": int(len(X_tr)),
        "oos_size": n,
        "correct_predictions": k,
        "oos_accuracy": round(accuracy, 4),
        "oos_accuracy_se": round(se, 4),
        "oos_f1": round(f1, 4),
        "oos_auc": round(auc, 4),
        "oos_p_value_binomial": round(p_value, 4),
        "oos_significant": bool(p_value < 0.05),
        "oos_period": f"{oos_start} → {oos_end}",
        # The drift reference. Held-out predictions only — in-sample output
        # would agree with the model by construction.
        "oos_probabilities": [round(float(v), 6) for v in proba],
        "n_reference": int(len(proba)),
        "reference_kind": "held_out_oos",
        "source": "ml/train_lstm_signal.py",
        "note": (
            "Held-out out-of-sample probabilities. The drift detector compares "
            "live predictions against this distribution."
        ),
    }
    with META_PATH.open("w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    logger.info("Saved %s and %s", MODEL_PATH, META_PATH)

    return {
        "model": "lstm_signal",
        "oos_accuracy": round(accuracy, 4),
        "oos_p_value_binomial": round(p_value, 4),
        "significant": bool(p_value < 0.05),
        "oos_size": n,
        "epochs_run": len(history.get("train_loss", []) if isinstance(history, dict) else []),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", default=None, help="Local OHLCV CSV (close-only OK)")
    parser.add_argument("--oos-years", type=float, default=3.0)
    parser.add_argument("--seq-len", type=int, default=DEFAULT_SEQ_LEN)
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--architecture", default="lstm", choices=["lstm", "transformer", "tcn", "hybrid"])
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    result = train(
        csv_path=args.csv,
        oos_years=args.oos_years,
        seq_len=args.seq_len,
        epochs=args.epochs,
        architecture=args.architecture,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
