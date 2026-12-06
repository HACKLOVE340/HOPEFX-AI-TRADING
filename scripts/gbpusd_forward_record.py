"""Daily read-only recorder for the frozen GBPUSD C1 spec (no orders, no registration).

Usage: python scripts/gbpusd_forward_record.py --features <forward_features.csv> --model <c1_model.joblib>
       [--log data/lineage/forward/gbpusd_c1.jsonl]

``forward_features.csv``: one row per UTC day on/after 2026-12-01 with ``day``, ``close`` and the 23
frozen C1 feature names, built from forward bars only. Writes the prediction for each day not yet
predicted and the outcome for each predicted day whose next close exists. NOT included yet: the
forward feature builder, and the frozen model file (fitting it was refused by the ml-pipeline hook,
which requires the owner's Gate A first).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import joblib
import numpy as np
import pandas as pd

from ml.forward import gbpusd_c1 as F


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--log", type=Path, default=REPO / F.DEFAULT_LOG)
    a = ap.parse_args()
    sha = hashlib.sha256(a.model.read_bytes()).hexdigest()
    model = joblib.load(a.model)  # a file this lane would write under data/lineage, not a registry artifact
    df = pd.read_csv(a.features, parse_dates=["day"]).sort_values("day").reset_index(drop=True)
    done = {(r["kind"], r["day"]) for r in F._read(a.log)}
    for i, row in df.iterrows():
        day = row["day"].date()
        if day < F.FORWARD_START:
            continue
        x = row[list(F.FEATURES)].to_numpy(float)
        if ("prediction", day.isoformat()) not in done and np.isfinite(x).all():
            p = float(model.predict_proba(x.reshape(1, -1))[0, 1])
            F.record_prediction(a.log, day, p, model_sha256=sha, features=dict(zip(F.FEATURES, x, strict=True)))
            done.add(("prediction", day.isoformat()))
        if ("prediction", day.isoformat()) in done and ("outcome", day.isoformat()) not in done and i + 1 < len(df):
            F.record_outcome(a.log, day, float(row["close"]), float(df.loc[i + 1, "close"]))
    print(F.summary(a.log))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
