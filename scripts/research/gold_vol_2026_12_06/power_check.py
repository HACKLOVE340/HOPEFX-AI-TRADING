"""Step 1: power of a one-sided Diebold-Mariano test on QLIKE vs Log-HAR, BEFORE any candidate is scored.

Uses ONLY the burn-in block (sessions before 2015-01-01, never out-of-sample) and ONLY baseline-vs-
baseline loss differentials (Log-HAR vs HAR, vs EWMA(0.94), vs persistence). No TTM, HAR-RS or HAR-CJ
forecast is computed here. MDE = (z_{1-alpha/m} + z_{0.80}) * sqrt(LRV / n_oos), n_oos = planned OOS origins.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vol_data as vd
import vol_models as vm

d = pd.read_parquet(vd.ROOT / ".cache" / "gold-vol" / "oanda_daily.parquet")
OOS_START = pd.Timestamp("2015-01-01", tz="UTC")
burn = d[d.index < OOS_START]
n_oos_rows = int((d.index >= OOS_START).sum())
first = int(np.searchsorted(burn.index, pd.Timestamp("2012-01-01", tz="UTC")))
out = {
    "burn_in": [str(burn.index[0].date()), str(burn.index[-1].date())],
    "burn_in_eval_from": str(burn.index[first].date()),
    "n_oos_sessions": n_oos_rows,
    "published_gain_rel": [0.013, 0.018],
    "horizons": {},
}
rv = burn["rv_total"].to_numpy(float)
ew = vm.ewma_riskmetrics(burn)
for h in (1, 5, 22):
    last = len(burn) - h - 1
    y = vm.target(rv, h)
    lh = vm.walk_har(burn, "loghar", h, first, last)
    ha = vm.walk_har(burn, "har", h, first, last)
    base = {"har": ha["F"], "ewma": np.maximum(ew, 1e-12), "persistence": rv.copy()}
    ok = np.isfinite(lh["F"]) & np.isfinite(y)
    ql_lh = vm.qlike(y[ok], lh["F"][ok])
    mean_q = float(ql_lh.mean())
    n_plan = n_oos_rows - h
    rows = {}
    for k, f in base.items():
        dd = vm.qlike(y[ok], f[ok]) - ql_lh
        lag = vm.nw_lag(len(dd), h)
        lrv = vm.nw_lrv(dd, lag)
        rows[k] = {
            "mean_qlike_other": float(
                vm.qlike(y[ok], f[ok]).mean()
            ),  # healer: ignore: one-off research script, not imported by production
            "lrv_rel": lrv / mean_q**2,
            "sd_rel": float(dd.std() / mean_q),
            "nw_lag": lag,
        }
    mde = {}
    for m in (12, 8, 6, 4, 3, 1):
        z = stats.norm.ppf(1 - 0.05 / m) + stats.norm.ppf(0.80)
        mde[str(m)] = {
            k: float(z * np.sqrt(r["lrv_rel"] / n_plan)) for k, r in rows.items()
        }  # healer: ignore: one-off research script, not imported by production
    out["horizons"][str(h)] = {
        "n_burn_eval": int(ok.sum()),
        "mean_qlike_loghar": mean_q,
        "pairs": rows,
        "mde_rel_by_family_size": mde,
        "n_oos_planned": n_plan,
    }
    print(h, json.dumps(out["horizons"][str(h)], indent=0)[:1500])
(HERE / "power.json").write_text(json.dumps(out, indent=1))
