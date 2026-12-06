"""Data quality and OANDA-vs-Dukascopy cross-check for daily realized variance (no model is scored)."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vol_data as vd

W = vd.ROOT / ".cache" / "gold-vol"
meta = json.loads((W / "build_meta.json").read_text())
o, k = pd.read_parquet(W / "oanda_daily.parquet"), pd.read_parquet(W / "duka_daily.parquet")
oraw, kraw = pd.read_parquet(W / "oanda_daily_raw.parquet"), pd.read_parquet(W / "duka_daily_raw.parquet")
out = {
    "build": meta,
    "seal": str(vd.SEAL),
    "max_session_oanda": str(o.index.max()),
    "max_session_duka": str(k.index.max()),
}
for name, raw in (("oanda", oraw), ("duka", kraw)):
    wd = raw[~raw["weekend"]]
    nominal = np.where(wd.index.dayofweek == 0, 1320, 1380)  # 22 h Monday (winter), 23 h otherwise
    miss = np.clip(nominal - wd["n_min"].to_numpy(), 0, None)
    out[f"{name}_missing_minutes_per_session"] = {
        "nominal_rule": "1380 min (23 h) Tue-Fri, 1320 min Monday",
        "median": float(np.median(miss)),
        "p90": float(np.quantile(miss, 0.9)),
        "p99": float(np.quantile(miss, 0.99)),
        "share_sessions_missing_gt_60": float(np.mean(miss > 60)),
        "low_coverage_dropped_by_year": {
            str(y): int(v)
            for y, v in (wd["coverage"] < vd.COVERAGE_MIN)
            .groupby(wd.index.year)
            .sum()
            .items()  # healer: ignore: one-off research script, not imported by production
        },
    }
    out[f"{name}_gap_share_of_total_variance"] = float(
        raw["gap2"].sum() / raw["rv_total"].sum()
    )  # healer: ignore: one-off research script, not imported by production
common = o.index.intersection(k.index)
c = {"sessions_common": int(len(common)), "first": str(common.min().date()), "last": str(common.max().date())}
for col in ("rv_total", "rv", "gap2", "bpv"):
    a, b = o.loc[common, col], k.loc[common, col]
    ok = (a > 0) & (b > 0)
    la, lb = np.log(a[ok]), np.log(b[ok])  # healer: ignore: one-off research script, not imported by production
    slope = float(np.polyfit(lb, la, 1)[0])
    c[col] = {
        "corr_log": float(np.corrcoef(la, lb)[0, 1]),
        "corr_level": float(np.corrcoef(a, b)[0, 1]),
        "mean_ratio_oanda_over_duka": float(a.sum() / b.sum()),
        "median_daily_ratio": float(np.median(a[ok] / b[ok])),
        "mean_log_diff": float((la - lb).mean()),  # healer: ignore: one-off research script, not imported by production
        "slope_log_oanda_on_duka": slope,
        "n": int(ok.sum()),
    }
rc = np.corrcoef(o.loc[common, "r_cc"], k.loc[common, "r_cc"])[0, 1]
c["r_cc_corr"] = float(rc)
by_year = {}
for y in sorted(set(common.year)):
    ix = common[common.year == y]
    by_year[str(y)] = {
        "corr_log_rv_total": float(
            np.corrcoef(np.log(o.loc[ix, "rv_total"]), np.log(k.loc[ix, "rv_total"]))[0, 1]
        ),  # healer: ignore: one-off research script, not imported by production
        "mean_ratio": float(
            o.loc[ix, "rv_total"].sum() / k.loc[ix, "rv_total"].sum()
        ),  # healer: ignore: one-off research script, not imported by production
        "n": int(len(ix)),
    }
c["by_year"] = by_year
out["cross_check_2016_2024"] = c
out["only_in_oanda"] = int(len(o.index[(o.index >= common.min())].difference(k.index)))
out["only_in_duka"] = int(len(k.index.difference(o.index)))
(HERE / "validation.json").write_text(json.dumps(out, indent=1))
print(json.dumps({x: out[x] for x in out if x != "build"}, indent=1)[:4000])
