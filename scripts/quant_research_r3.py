"""Run the pre-registered round-3 family (docs/ai/research/QUANT_RESEARCH_2026-11-30_R3.md) once.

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
MACRO3 = ["real10_d1", "real10_d5", "be10_d1", "be10_d5", "cot_net", "cot_d1", "cot_d4", "cot_missing"]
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
    ap.add_argument("--primary", type=Path, required=True)
    ap.add_argument(
        "--fit-forward-model",
        type=Path,
        default=None,
        help="the single Gate-B-scoped C1 fit: all usable GBPUSD dev rows -> joblib (no trial, no ledger)",
    )
    ap.add_argument(
        "--dump-table", default=None, help="write one symbol's dev feature table to .cache (no model, no trial)"
    )
    ap.add_argument("--confirm", default=None, help="run only the frozen single-symbol trial C1_<SYM>")
    ap.add_argument("--ledger", type=Path, default=REPO / trial_ledger.DEFAULT_LEDGER)
    ap.add_argument("--out", type=Path, default=REPO / ".cache/hf-data/quant-research-r3.json")
    a = ap.parse_args()

    tre = R.treasury_features(a.mirror / "macro" / "treasury.csv")
    real = R.treasury_real_features(a.primary / "treasury")
    cot = R.read_cot(a.primary / "cftc")
    m1rv = {}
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
            if not (a.dump_table or a.fit_forward_model):  # the direction table needs no M1 bars
                rv1 = R.m1_daily_rv(a.mirror, sym, daily.index)
                d1 = daily.assign(rv=rv1).dropna(subset=["rv"])
                d1 = d1[d1["rv"] > 0]
                m1rv[sym] = symbol_table(d1, sym, horizons=(1,))
            c = R.cot_features(cot, sym, daily.index)
            for col in c.columns:
                t[col] = c[col].to_numpy()
            tables[sym] = t
    gsr = np.log(dailies["XAUUSD"]["close"] / dailies["XAGUSD"]["close"]).dropna()
    macro = pd.DataFrame({"gsr_d1": gsr.diff(1), "gsr_d5": gsr.diff(5)}).join(tre, how="left")
    macro = macro.reindex(sorted(set(macro.index) | set(tre.index))).ffill(limit=3)
    for t in tables.values():
        t[MACRO] = macro.reindex(pd.DatetimeIndex(t["date"])).to_numpy()
        rr = real.reindex(sorted(set(real.index) | set(pd.DatetimeIndex(t["date"])))).ffill(limit=3)
        t[MACRO3[:4]] = rr.reindex(pd.DatetimeIndex(t["date"])).to_numpy()
    feats = INTRA + MACRO + MACRO3
    res = []

    def direction(tid, t, pooled):
        t = t.dropna(subset=feats + ["y_dir1", "fwdret1"]).reset_index(drop=True)
        t = t[np.isfinite(t[feats].to_numpy(float)).all(axis=1)].reset_index(drop=True)
        y, d, s = t["y_dir1"].to_numpy(int), t["date"].to_numpy(), t["symbol"].to_numpy()
        p = R.oof_proba("logistic", t[feats].to_numpy(float), y, d, s, pooled=pooled, spec=SPEC)
        ret = R._costed(np.where(p >= 0.5, 1.0, -1.0), t["fwdret1"].to_numpy(float), s)
        return R.score_classifier(tid, y, p, d, ret, SPEC)

    if a.fit_forward_model:
        import hashlib

        import joblib

        from ml.benchmark import models
        from ml.forward.gbpusd_c1 import FEATURES

        assert tuple(feats) == FEATURES, "forward feature list drifted from the frozen C1 spec"
        t = tables["GBPUSD"].dropna(subset=feats + ["y_dir1"])
        t = t[np.isfinite(t[feats].to_numpy(float)).all(axis=1)]
        clf = models._classifier("logistic", SPEC.seed)
        clf.fit(t[feats].to_numpy(float), t["y_dir1"].to_numpy(int))
        a.fit_forward_model.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(clf, a.fit_forward_model)
        digest = hashlib.sha256(a.fit_forward_model.read_bytes()).hexdigest()
        print("rows", len(t), "first", t["date"].min(), "last", t["date"].max(), "sha256", digest)
        return 0
    if a.dump_table:
        out = REPO / ".cache" / f"c1_table_{a.dump_table}.parquet"
        tables[a.dump_table][["date", "symbol", *feats, "y_dir1", "fwdret1"]].to_parquet(out)
        print("wrote", out, len(tables[a.dump_table]))
        return 0
    if a.confirm:
        res.append(direction(f"C1_{a.confirm}", tables[a.confirm], False))
        R.finalize(res, ledger=a.ledger, sources=sources | {"round": "C1"})
        a.out.with_name(f"quant-research-c1-{a.confirm}.json").write_text(
            json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
        )
        r = res[0]
        print(
            r["trial"],
            r["n"],
            r["accuracy"],
            r["baseline"],
            r["auc_ci_low"],
            r["skill"],
            r["p"],
            r["p_holm"],
            r["dsr"],
            r.get("dsr_n_trials"),
            r["verdict"],
        )
        return 0
    for sym, t in tables.items():
        res.append(direction(f"R3a_{sym}", t, False))
    res.append(direction("R3a_POOLED", pd.concat(tables.values(), ignore_index=True), True))

    sized, unsized = {}, {}
    diag = {}
    for sym, t in m1rv.items():
        v = t.dropna(subset=R.HAR_X + ["y_vol1", "fwdret1"]).reset_index(drop=True)
        h1t = tables[sym].set_index("date")
        h1_pred = R.oof_har(h1t.dropna(subset=R.HAR_X + ["y_vol1"]).reset_index(), SPEC)
        hp = pd.Series(h1_pred, index=h1t.dropna(subset=R.HAR_X + ["y_vol1"]).index)
        har = R.oof_har(v, SPEC)
        ok = np.isfinite(har)
        both = ok & np.isfinite(hp.reindex(v["date"]).to_numpy())
        diag[sym] = {
            "mse_har_m1": float(np.mean((har[both] - v["y_vol1"].to_numpy()[both]) ** 2)),
            "mse_har_h1_on_m1_target": float(
                np.mean((hp.reindex(v["date"]).to_numpy()[both] - v["y_vol1"].to_numpy()[both]) ** 2)
            ),
            "n": int(both.sum()),
        }
        sig = np.sqrt(np.exp(har[ok]))  # healer: ignore: har[ok] is finite and exp(...) > 0
        target = pd.Series(sig).expanding().median().shift(1).bfill().to_numpy()
        pos = np.clip(target / sig, 0, 3)
        s, ret, dts = v["symbol"].to_numpy()[ok], v["fwdret1"].to_numpy(float)[ok], v["date"].to_numpy()[ok]
        rc, rb = R._costed(pos, ret, s), R._costed(np.ones_like(pos), ret, s)
        sized[sym], unsized[sym] = pd.Series(rc, index=dts), pd.Series(rb, index=dts)
        res.append(R.score_returns_diff(f"R3b_{sym}", rc, rb, dts, SPEC))
    ps = pd.DataFrame(sized).mean(axis=1, skipna=True).dropna()
    pu = pd.DataFrame(unsized).mean(axis=1, skipna=True).reindex(ps.index)
    res.append(R.score_returns_diff("R3b_POOLED", ps.to_numpy(), pu.to_numpy(), ps.index.to_numpy(), SPEC))
    res.append(
        {
            "trial": "R3b_TimesFM_peer",
            "status": "NOT_RUN",
            "p": None,
            "skill": None,
            "reason": "no TimesFM commit on origin/claude/brave-hamilton-f9ih9s at registration",
        }
    )

    R.finalize(res, ledger=a.ledger, sources=sources | {"round": "R3"})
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
    print(json.dumps(diag, indent=0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
