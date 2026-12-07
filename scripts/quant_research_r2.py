"""Run the pre-registered round-2 family (docs/ai/research/QUANT_RESEARCH_2026-11-30_R2.md) once.

Usage: python scripts/quant_research_r2.py --mirror .cache/hf-data --raw-dir <Dukascopy/Coinbase raw dir>
Development data only; nothing is registered.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from ml.benchmark import research as R
from ml.benchmark.data import daily_from_h1, load_h1, symbol_table
from ml.benchmark.harness import DEFAULT_SYMBOLS, BenchmarkSpec
from ml.validation import trial_ledger

SPEC = BenchmarkSpec()
INTRA = ["h1_ret1", "h1_ret4", "ret_1", "lrv_d", "lrv_w", "range_d", "close_loc"]
MACRO = ["gsr_d1", "gsr_d5", "y2_d1", "y2_d5", "y10_d1", "y10_d5", "slope_d1", "slope_d5"]


def quality(sym, bars, daily, raw_dir):
    h = bars.frame
    gap = h.index.to_series().diff().dt.total_seconds() / 3600
    wk = h.index.dayofweek < 4
    r = np.log(h["close"]).diff()  # healer: ignore: log of H1 closes; assumes close > 0 (load_h1 does not enforce it)
    q = {
        "h1_rows": len(h),
        "first": str(h.index.min()),
        "last": str(h.index.max()),
        "weekday_gaps_gt_3h": int(((gap > 3) & wk).sum()),
        "flat_bars": int((h["high"] == h["low"]).sum()),
        "spikes_gt_10sd": int((r.abs() > 10 * r.std()).sum()),
    }
    try:
        ref, _ = daily_from_h1(load_h1(sym, raw_dir=raw_dir))
        j = pd.concat([np.log(daily["close"]), np.log(ref["close"])], axis=1, join="inner").dropna()
        dlt = (j.iloc[:, 0] - j.iloc[:, 1]).abs()
        q.update(
            overlap_days=len(j),
            median_abs_log_diff=float(dlt.median()),
            share_days_gt_0p5pct=float((dlt > 0.005).mean()),
        )
    except Exception as exc:  # reference history missing is reported, not hidden
        q["cross_source"] = f"UNMEASURED: {type(exc).__name__}: {exc}"
    return q


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mirror", type=Path, required=True)
    ap.add_argument("--raw-dir", type=Path, required=True)
    ap.add_argument("--ledger", type=Path, default=REPO / trial_ledger.DEFAULT_LEDGER)
    ap.add_argument("--out", type=Path, default=REPO / ".cache/hf-data/quant-research-r2.json")
    a = ap.parse_args()

    tre = R.treasury_features(a.mirror / "macro" / "treasury.csv")
    dailies, tables, sources, qual = {}, {}, {}, {}
    for sym in (*DEFAULT_SYMBOLS, "XAGUSD"):
        bars = R.load_mirror_h1(sym, a.mirror)
        daily, _ = daily_from_h1(bars)
        dailies[sym], sources[sym] = daily, bars.sha256
        if sym in DEFAULT_SYMBOLS:
            qual[sym] = quality(sym, bars, daily, a.raw_dir)
            t = symbol_table(daily, sym, horizons=(1,))
            f = R.intraday_features(bars.frame, daily)
            for c in ("h1_ret1", "h1_ret4", "range_d", "close_loc"):
                t[c] = f[c].to_numpy()
            tables[sym] = t
    gsr = np.log(dailies["XAUUSD"]["close"] / dailies["XAGUSD"]["close"]).dropna()
    macro = pd.DataFrame({"gsr_d1": gsr.diff(1), "gsr_d5": gsr.diff(5)}).join(tre, how="left")
    macro = macro.reindex(sorted(set(macro.index) | set(tre.index))).ffill(limit=3)
    for t in tables.values():
        t[MACRO] = macro.reindex(pd.DatetimeIndex(t["date"])).to_numpy()
    feats = INTRA + MACRO
    res = []

    def direction(tid, t, pooled):
        t = t.dropna(subset=feats + ["y_dir1", "fwdret1"]).reset_index(drop=True)
        t = t[np.isfinite(t[feats].to_numpy(float)).all(axis=1)].reset_index(drop=True)
        y, d, s = t["y_dir1"].to_numpy(int), t["date"].to_numpy(), t["symbol"].to_numpy()
        p = R.oof_proba("logistic", t[feats].to_numpy(float), y, d, s, pooled=pooled, spec=SPEC)
        ret = R._costed(np.where(p >= 0.5, 1.0, -1.0), t["fwdret1"].to_numpy(float), s)
        return R.score_classifier(tid, y, p, d, ret, SPEC)

    for sym, t in tables.items():
        res.append(direction(f"R2a_{sym}", t, False))
    res.append(direction("R2a_POOLED", pd.concat(tables.values(), ignore_index=True), True))

    sized, unsized = {}, {}
    for sym, t in tables.items():
        v = t.dropna(subset=R.HAR_X + ["y_vol1", "fwdret1"]).reset_index(drop=True)
        har = R.oof_har(v, SPEC)
        ok = np.isfinite(har)
        sig = np.sqrt(np.exp(har[ok]))
        target = pd.Series(sig).expanding().median().shift(1).bfill().to_numpy()
        pos = np.clip(target / sig, 0, 3)
        s, ret, dts = v["symbol"].to_numpy()[ok], v["fwdret1"].to_numpy(float)[ok], v["date"].to_numpy()[ok]
        rc, rb = R._costed(pos, ret, s), R._costed(np.ones_like(pos), ret, s)
        sized[sym], unsized[sym] = pd.Series(rc, index=dts), pd.Series(rb, index=dts)
        res.append(R.score_returns_diff(f"R2b_{sym}", rc, rb, dts, SPEC))
    ps = pd.DataFrame(sized).dropna().mean(axis=1)
    pu = pd.DataFrame(unsized).reindex(ps.index).mean(axis=1)
    res.append(R.score_returns_diff("R2b_POOLED", ps.to_numpy(), pu.to_numpy(), ps.index.to_numpy(), SPEC))
    res.append(
        {
            "trial": "R2b_TimesFM_peer",
            "status": "NOT_RUN",
            "p": None,
            "skill": None,
            "reason": "no TimesFM commit on origin/claude/brave-hamilton-f9ih9s at registration",
        }
    )

    R.finalize(res, ledger=a.ledger, sources=sources | {"round": "R2"})
    a.out.write_text(
        json.dumps(
            {"trials": res, "quality": qual, "sources_h1_sha256": sources},
            indent=1,
            default=lambda o: o.item() if hasattr(o, "item") else str(o),
        )
    )
    for r in res:
        print(
            r["trial"],
            r["status"],
            r.get("accuracy"),
            r.get("baseline"),
            r.get("auc_ci_low"),
            r.get("sharpe_candidate_daily"),
            r.get("sharpe_baseline_daily"),
            r.get("p"),
            r.get("p_holm"),
            r.get("dsr"),
            r.get("verdict"),
        )
    print(json.dumps(qual, indent=0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
