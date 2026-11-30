"""ml-pipeline steps 1-8 artifacts for the frozen GBPUSD C1 forward model (no model is fitted here).

Reads `.cache/c1_table_GBPUSD.parquet` (written by `scripts/quant_research_r3.py --dump-table GBPUSD`,
development rows only: every bar before 2024-07-10) and writes `ml_pipeline/data_profile.json`
and the step 1, 2 and 4 figures through the vendored `ml_pipeline/guard.py` (Apache-2.0).
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "ml_pipeline"))

import guard
import numpy as np
import pandas as pd

from ml.benchmark.data import FROZEN_TEST_START_TS
from ml.benchmark.harness import BenchmarkSpec, folds_by_date
from ml.forward.gbpusd_c1 import FEATURES

STATE = REPO / "ml_pipeline"


def main() -> int:
    t = pd.read_parquet(REPO / ".cache/c1_table_GBPUSD.parquet")
    assert t["date"].max() < FROZEN_TEST_START_TS, "a protected-split row reached the artifacts"
    t = t.dropna(subset=["y_dir1"]).reset_index(drop=True)
    df = t[["date", *FEATURES, "y_dir1"]].copy()
    df["date"] = df["date"].dt.tz_localize(None)
    df["y_dir1"] = df["y_dir1"].astype(int)
    guard.profile(df, target="y_dir1", time_col="date", state_dir=STATE)
    guard.eda_figures(df, target="y_dir1", time_col="date", state_dir=STATE)

    # Step 4/6: the purged, embargoed expanding walk-forward the C1 evaluation used.
    plt = guard._plt()
    usable = t.dropna(subset=list(FEATURES))
    usable = usable[np.isfinite(usable[list(FEATURES)].to_numpy(float)).all(axis=1)].reset_index(drop=True)
    dates = usable["date"].to_numpy()
    spec = BenchmarkSpec()
    f, ax = plt.subplots(figsize=(9, 3.5))
    rows = []
    for k, (tr, va) in enumerate(folds_by_date(dates, horizon=1, spec=spec)):
        d_tr, d_va = pd.to_datetime(dates[tr]), pd.to_datetime(dates[va])
        ax.barh(k, (d_tr.max() - d_tr.min()).days, left=d_tr.min(), color="tab:blue")
        ax.barh(k, (d_va.max() - d_va.min()).days, left=d_va.min(), color="tab:orange")
        rows.append((len(tr), len(va), d_va.min().date(), d_va.max().date()))
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"fold {k + 1}" for k in range(len(rows))])
    ax.set_title("C1 purged walk-forward: train (blue) / out-of-fold (orange), embargo 5 days")
    oos = ", ".join(f"{a}..{b} ({v} rows)" for _, v, a, b in rows)
    guard.fig(
        4,
        "walk_forward_split",
        f,
        f"{len(rows)} expanding folds over {len(usable):,} usable GBPUSD dev rows with purge = 1 day and a "
        f"{spec.embargo}-day embargo; out-of-fold windows {oos}. No random split: rows are dates.",
        STATE,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
