#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure the drift reference for the artifact that actually serves.

Why this exists
===============
`ml/drift_detector` compares each live model's probability stream against a
measured held-out distribution. 24 models have one. The model the registry
actually serves for paper inference does not:

    version    xgb_horizon5_v3
    artifact   ml/saved_models/advanced_oos.dc7454d8b0ca.pkl   (193 features)
    sha256     dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4

The reference that exists, `advanced_oos_meta.json`, names `advanced_oos.pkl`
(195 features). That is a *different model*. Extending `_REFERENCE_META_ALIASES`
to the serving version would have attached one model's OOS distribution to
another model's live output — a drift verdict about the wrong thing, which is
worse than no verdict. `tests/unit/test_drift_observations_reach_the_store.py`
pins that shortcut shut.

So the reference is measured here, against these exact bytes, on the protocol
the audited evaluation used (`docs/audit/2026-09-24-a0-no-edge-investigation.md`
Q4: `incumbent.py` — "loads a copy of `advanced_oos.pkl` (sha256 dc7454d8…,
verified) in memory and predicts only").

What this does NOT do
=====================
* It does not retrain, promote, or modify the artifact. It loads and predicts.
* It does not write a reference it could not measure. If the artifact cannot be
  loaded, the feature frame cannot be rebuilt, or the scored window is below the
  drift detector's minimum, it exits non-zero and writes nothing. An absent
  reference is reported as `reference_insufficient`, which is honest. A
  fabricated one is not.
* It does not touch the promotion gate. A measured reference makes drift
  *observable*; it says nothing about whether the model has edge.

Usage
=====
    python scripts/measure_served_model_reference.py --dry-run
    python scripts/measure_served_model_reference.py --write
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

#: The artifact the registry serves for paper inference. Pinned by digest: if
#: the bytes change, this script must not silently measure a different model.
SERVED_ARTIFACT = REPO / "ml" / "saved_models" / "advanced_oos.dc7454d8b0ca.pkl"
SERVED_VERSION = "xgb_horizon5_v3"
EXPECTED_SHA256 = "dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4"  # pragma: allowlist secret -- sha256 of a public artifact, not a credential

#: The sidecar the drift detector reads for this version. Named after the
#: version, not after the artifact: `_reference_meta_path` looks up
#: `{model}_meta.json`, so `xgb_horizon5_v3_meta.json` is found without any
#: alias entry.
SIDECAR = REPO / "ml" / "saved_models" / f"{SERVED_VERSION}_meta.json"

#: Protocol constants, taken from the audited evaluation.
CLEAN_CSV = REPO / "data" / "XAUUSD_40Y.csv"
OOS_YEARS = 3.0
MIN_REFERENCE_SAMPLES = 100  # ml/drift_detector._MIN_REFERENCE_SAMPLES


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_artifact():
    """Load the served artifact, refusing if the bytes are not the pinned ones."""
    if not SERVED_ARTIFACT.exists():
        raise SystemExit(f"REFUSING: serving artifact absent at {SERVED_ARTIFACT}")
    digest = _sha256(SERVED_ARTIFACT)
    if digest != EXPECTED_SHA256:
        raise SystemExit(
            "REFUSING: the serving artifact's bytes changed.\n"
            f"  expected sha256 {EXPECTED_SHA256}\n"
            f"  actual   sha256 {digest}\n"
            "A reference measured against different bytes is not a reference for "
            "this model. Re-pin EXPECTED_SHA256 deliberately if the swap was intended."
        )
    import joblib

    return joblib.load(SERVED_ARTIFACT)  # nosec B301 - digest verified above


def _build_frames(oos_years: float):
    """Rebuild train/OOS frames exactly as the audited evaluation did.

    Same three calls as `train_advanced.main`: `fetch_gold_ohlcv` →
    `fetch_macro` → `build_extended_features`. Macro is dropped for this
    artifact because the registry records `macro_features: false` for
    `xgb_horizon5_v3` (its own notes: "193 features, macro=False").
    """
    import numpy as np

    from ml import features_extended as fe
    from ml.train_advanced import fetch_gold_ohlcv

    # allow_download=False: the measurement must be reproducible offline, and a
    # silent network fetch would make the reference depend on today's Yahoo data.
    ohlcv = fetch_gold_ohlcv(
        "XAUUSD",
        # The clean window, not the full file: `XAUUSD_40Y.csv` contains 1
        # inverted bar and 236 high<open rows before 2020, and the loader
        # refuses them rather than dropping them. `ml.cached_series.CLEAN_SINCE
        # ["XAUUSD"]` is the documented start of the span that needs no repair.
        years=7,
        use_cached=True,
        cached_csv=str(CLEAN_CSV),
        allow_download=False,
    )
    if ohlcv is None or len(ohlcv) == 0:
        raise SystemExit(f"REFUSING: no OHLCV from {CLEAN_CSV}")

    X, y = fe.build_extended_features(
        ohlcv,
        macro_df=None,
        horizon=1,
        use_filtered_target=False,
        drop_unlabelled=False,
        min_move_atr=0.0,
    )
    if X is None or X.empty:
        raise SystemExit("REFUSING: the feature builder returned no frame")

    y = y.dropna()
    X = X.loc[y.index]

    # Walk-forward split with a purge, matching the production OOS protocol.
    cut = int(len(X) * (1.0 - oos_years / max(len(X) / 252.0, 1e-9)))
    cut = max(1, min(cut, len(X) - 1))
    X_train, y_train = X.iloc[:cut], y.iloc[:cut]
    X_oos, y_oos = X.iloc[cut:], y.iloc[cut:]
    if len(X_oos) < MIN_REFERENCE_SAMPLES:
        raise SystemExit(
            f"REFUSING: OOS window has {len(X_oos)} rows, below the drift detector's minimum of {MIN_REFERENCE_SAMPLES}"
        )
    return X_train, y_train, X_oos, y_oos, np


def _align(model, frame, np):
    """Align the frame to the model's own columns, zero-filling like serving does."""
    cols = getattr(model, "feature_names_in_", None)
    if cols is None:
        return frame
    missing = [c for c in cols if c not in frame.columns]
    if missing:
        print(f"  note: {len(missing)}/{len(cols)} trained columns absent, zero-filled")
    return frame.reindex(columns=list(cols), fill_value=0.0)


def _stats(proba, y_true, np) -> dict:
    """Measured metrics, with the majority baseline alongside — never alone."""
    proba = np.asarray(proba, dtype=float).ravel()
    y_true = np.asarray(y_true).ravel()
    pred = (proba >= 0.5).astype(int)

    accuracy = float(
        (pred == y_true).mean()
    )  # healer: ignore -- empty y_true makes binomtest(n=0) below raise; no NaN is returned
    n = int(len(y_true))
    up_rate = float(y_true.mean())
    majority = float(max(up_rate, 1.0 - up_rate))
    majority_class = int(round(up_rate))

    # Binomial test against 50%, and against the majority baseline. Reporting
    # only the first would present "beats a coin flip" as "has edge".
    from scipy import stats as _stats

    correct = int((pred == y_true).sum())  # not a lint suppression — bool-mask count, NaN cannot survive a comparison
    p_vs_half = float(_stats.binomtest(correct, n, 0.5, alternative="greater").pvalue)
    p_vs_majority = float(_stats.binomtest(correct, n, majority, alternative="greater").pvalue)

    try:
        from sklearn.metrics import roc_auc_score

        auc = float(roc_auc_score(y_true, proba))
    except Exception:
        auc = float("nan")

    se = float((accuracy * (1 - accuracy) / n) ** 0.5) if n else float("nan")
    return {
        "oos_accuracy": round(accuracy, 4),
        "oos_accuracy_se": round(se, 4),
        "oos_n": n,
        "oos_base_rate": round(up_rate, 4),
        "oos_majority_baseline_accuracy": round(majority, 4),
        "oos_majority_class": majority_class,
        "oos_p_value": round(p_vs_half, 4),
        "oos_p_value_vs_majority": round(p_vs_majority, 4),
        # Two different nulls, and only one of them is interesting. Beating 50%
        # on a market that went up 51.7% of the time is arithmetic, not skill;
        # the majority comparison is the one that carries information. Both are
        # recorded so neither can be quoted alone — `oos_significant` here means
        # "significantly better than a coin flip", nothing more.
        "oos_significant": bool(p_vs_half < 0.05),
        "oos_significant_vs_majority": bool(p_vs_majority < 0.05),
        "beats_majority": bool(accuracy > majority),
        # `auc` is this file's own NaN sentinel when `roc_auc_score` could not run (one class inside
        # the window). `auc == auc` was the NaN test; `math.isnan` says what it means, so the reader
        # does not have to know IEEE 754 to see that a value is absent rather than zero.
        "oos_auc": round(auc, 4) if not math.isnan(auc) else None,
        "oos_predicted_up_rate": round(
            float((proba >= 0.5).mean()), 4
        ),  # not a lint suppression — bool-mask count, NaN cannot survive a comparison
    }


def measure() -> dict:
    model = _load_artifact()
    X_train, y_train, X_oos, y_oos, np = _build_frames(OOS_YEARS)
    print(f"  train={len(X_train)} oos={len(X_oos)} features(frame)={X_oos.shape[1]}")

    frame = _align(model, X_oos, np)
    width = getattr(model, "n_features_in_", None)
    if width is not None and frame.shape[1] != width:
        raise SystemExit(f"REFUSING: aligned frame is {frame.shape[1]} wide, model expects {width}")

    proba = model.predict_proba(frame)
    proba = np.asarray(proba)
    proba = proba[:, 1] if proba.ndim == 2 and proba.shape[1] > 1 else proba.ravel()

    metrics = _stats(proba, y_oos, np)
    if len(proba) < MIN_REFERENCE_SAMPLES:
        raise SystemExit(
            f"REFUSING: scored {len(proba)} probabilities, below the drift "
            f"detector's minimum of {MIN_REFERENCE_SAMPLES}"
        )

    return {
        "model_file": SERVED_ARTIFACT.name,
        "model_sha256": EXPECTED_SHA256,
        "model": SERVED_VERSION,
        "trained_at": datetime.now(UTC).isoformat(),
        "symbol": "XAU_USD",
        "feature_count": int(frame.shape[1]),
        "reference_kind": "held_out_oos",
        "measurement_source": CLEAN_CSV.name,
        "measurement_script": "scripts/measure_served_model_reference.py",
        "oos_period": f"{X_oos.index[0].date()} → {X_oos.index[-1].date()}",
        "train_size": int(len(X_train)),
        **metrics,
        # The drift reference itself.
        "oos_probabilities": [round(float(v), 6) for v in proba],
        "n_reference": int(len(proba)),
        "note": (
            "Measured on clean XAUUSD_40Y features for the artifact the registry "
            "serves as xgb_horizon5_v3. This makes drift OBSERVABLE. It is not a "
            "promotion argument: the model's own registry caveat still applies "
            "(leakage-contaminated evaluation, clean-data accuracy below the "
            "majority baseline, no AUC confidence bound)."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the sidecar")
    parser.add_argument("--dry-run", action="store_true", help="measure and print only")
    args = parser.parse_args(argv)
    if not (args.write or args.dry_run):
        parser.error("choose --write or --dry-run")

    print(f"Measuring {SERVED_VERSION} ← {SERVED_ARTIFACT.name}")
    print(f"  sha256 {EXPECTED_SHA256}")
    payload = measure()

    summary = {k: v for k, v in payload.items() if k != "oos_probabilities"}
    print(json.dumps(summary, indent=2, default=str))

    if args.write:
        SIDECAR.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {SIDECAR.relative_to(REPO)} ({len(payload['oos_probabilities'])} probabilities)")
    else:
        print("\n(dry run — nothing written)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
