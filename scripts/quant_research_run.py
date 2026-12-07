"""Run the pre-registered quant research family Q01-Q13 once, on development data only.

Usage: python scripts/quant_research_run.py --raw-dir <dir with *_H1_raw.csv> [--ledger PATH] [--out PATH]
The family is declared in docs/ai/research/QUANT_RESEARCH_2026-11-30.md. Nothing is registered.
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
from ml.benchmark.harness import DEFAULT_SYMBOLS, BenchmarkSpec
from ml.validation import trial_ledger

SPEC = BenchmarkSpec()


def onehot(v):
    return np.stack([(v == k).astype(float) for k in (0, 1, 2)], axis=1)


def clean(t, cols):
    m = np.isfinite(t[cols].to_numpy(float)).all(axis=1)
    return t[m].reset_index(drop=True)


def classifier_trial(tid, t, feats, ycol, kind, pooled, pos_fn=None):
    t = clean(t, feats + [ycol, "fwdret1"])
    y, d, s = t[ycol].to_numpy(int), t["date"].to_numpy(), t["symbol"].to_numpy()
    p = R.oof_proba(kind, t[feats].to_numpy(float), y, d, s, pooled=pooled, spec=SPEC)
    pos = np.where(p >= 0.5, 1.0, -1.0) if pos_fn is None else pos_fn(t, p)
    ret = R._costed(pos, t["fwdret1"].to_numpy(float), s)
    return R.score_classifier(tid, y, p, d, ret, SPEC), t, p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", type=Path, required=True)
    ap.add_argument("--ledger", type=Path, default=REPO / trial_ledger.DEFAULT_LEDGER)
    ap.add_argument("--out", type=Path, default=REPO / "docs/audit/evidence/quant-research-2026-11-30.json")
    a = ap.parse_args()

    units, sources, h1s, dailies = {}, {}, {}, {}
    for sym in DEFAULT_SYMBOLS:
        t, daily, h1, sha = R.load_unit(sym, a.raw_dir)
        units[sym], sources[sym], h1s[sym], dailies[sym] = t, sha, h1, daily
        assert pd.Timestamp(t["date"].max()) < pd.Timestamp("2024-07-10", tz="UTC")
        t["tb5"] = R.triple_barrier(h1, daily).reindex(t["date"]).to_numpy()
        t["meta5"] = np.where(t["sma_side"] != 0, (t["sma_side"] * t["fwdret5"] > 0).astype(float), np.nan)
        t.loc[t["fwdret5"].isna(), "meta5"] = np.nan
        t["reg"] = t["reg5_prev"]
    dxy = R.dxy_proxy({s: dailies[s]["close"] for s in R.FX})
    X = units["XAUUSD"]
    X = X.join(dxy, on="date")
    P = pd.concat(units.values(), ignore_index=True)
    DIR = [c for c in X.columns if c.startswith("dir_")]
    for frame in (X, P):
        for k in (0, 1, 2):
            for c in DIR:
                frame[f"{c}_r{k}"] = frame[c] * (frame["reg"] == k)
    REGX = DIR + [f"{c}_r{k}" for k in (0, 1, 2) for c in DIR]

    def meta_pos(t, p):
        return np.where(p >= 0.5, t["sma_side"].to_numpy(float), 0.0)

    res, extra = [], {}
    r, *_ = classifier_trial("Q01", X, REGX, "y_dir5", "logistic", False)
    res.append(r)
    r, *_ = classifier_trial("Q02", P, REGX, "y_dir5", "logistic", True)
    res.append(r)
    r, *_ = classifier_trial("Q03", X, DIR, "tb5", "logistic", False)
    res.append(r)
    r, *_ = classifier_trial("Q04", P, DIR, "tb5", "hgb", True)
    res.append(r)
    for tid, frame, pooled in (("Q05", X, False), ("Q06", P, True)):
        r, t, _ = classifier_trial(tid, frame, DIR + ["sma_side"], "meta5", "logistic", pooled, meta_pos)
        unf = R._costed(t["sma_side"].to_numpy(float), t["fwdret1"].to_numpy(float), t["symbol"].to_numpy())
        r["unfiltered_rule_daily_sharpe"] = float(unf.mean() / unf.std())
        r["filtered_rule_daily_sharpe"] = float(np.mean(r["_returns"]) / np.std(r["_returns"]))
        res.append(r)
    DXY = ["dxy_1", "dxy_5", "dxy_20"]
    r, *_ = classifier_trial("Q07", X, DIR + DXY, "y_dir5", "logistic", False)
    res.append(r)
    r, *_ = classifier_trial("Q08", X, DIR + DXY, "y_dir5", "hgb", False)
    res.append(r)

    # Q09: HAR vol forecast used for sizing a long position
    V = clean(X, R.HAR_X + ["y_vol1", "fwdret1"])
    har = R.oof_har(V, SPEC)
    ok = np.isfinite(har)
    sig = np.sqrt(np.exp(har[ok]))
    target = pd.Series(sig).expanding().median().shift(1).bfill().to_numpy()
    pos = np.clip(target / sig, 0, 3)
    s = V["symbol"].to_numpy()[ok]
    ret = V["fwdret1"].to_numpy(float)[ok]
    res.append(
        R.score_returns_diff(
            "Q09", R._costed(pos, ret, s), R._costed(np.ones_like(pos), ret, s), V["date"].to_numpy()[ok], SPEC
        )
    )

    # Q10, Q11, Q13: stacked ensembles over level-1 OOS predictions
    for tid, frame, pooled, gated in (("Q10", X, False, False), ("Q11", P, True, False), ("Q13", X, False, True)):
        t = clean(frame, DIR + R.HAR_X + ["y_dir5", "fwdret1", "sma_side", "y_vol1", "reg"])
        y, d, sy = t["y_dir5"].to_numpy(int), t["date"].to_numpy(), t["symbol"].to_numpy()
        xd = t[DIR].to_numpy(float)
        lv = {
            "peer:logistic_dir": R.oof_proba("logistic", xd, y, d, sy, pooled=pooled, spec=SPEC),
            "peer:hgb_dir": R.oof_proba("hgb", xd, y, d, sy, pooled=pooled, spec=SPEC),
            "peer:har_vol": R.oof_har(t, SPEC),
            "peer:sma_rule": t["sma_side"].to_numpy(float),
        }
        gate = onehot(t["reg"].to_numpy()) if gated else None
        p, chosen, gains = R.stack(lv, y, d, sy, pooled=pooled, spec=SPEC, gate=gate, select=gated)
        ret = R._costed(np.where(p >= 0.5, 1.0, -1.0), t["fwdret1"].to_numpy(float), sy)
        ret[~np.isfinite(p)] = np.nan
        if gated and not chosen:
            res.append(
                {
                    "trial": tid,
                    "status": "MEASURED",
                    "p": None,
                    "skill": False,
                    "selected_components": [],
                    "reason": "forward selection: no component raised inner-OOS AUC above 0.5, so the "
                    "combined model is empty (no view); counted as a failed trial, p = 1",
                }
            )
            continue
        r = R.score_classifier(tid, y, p, d, np.nan_to_num(ret), SPEC)
        okp = np.isfinite(p)
        singles = {
            "peer:logistic_dir": lv["peer:logistic_dir"],
            "peer:hgb_dir": lv["peer:hgb_dir"],
            "peer:sma_rule": (lv["peer:sma_rule"] > 0).astype(float),
        }
        r["single_component_accuracy_same_rows"] = {
            k: float((((v[okp] >= 0.5).astype(int)) == y[okp]).mean()) for k, v in singles.items()
        }
        best = max(r["single_component_accuracy_same_rows"].values())
        r["beats_best_single"] = r.get("accuracy", 0) > best
        if not r["beats_best_single"]:
            r["skill"] = False if r.get("skill") else r.get("skill")
        r["selected_components"], r["auc_gain_by_step"] = chosen, gains
        extra[f"{tid}_complementarity"] = R.complementarity(
            {k: np.where(okp, v, np.nan) for k, v in singles.items()}, y, t["reg"].to_numpy(float)
        )
        res.append(r)

    # Q12: component-skill-weighted ensemble
    led = json.loads((REPO / "ml/component_skill_ledger.json").read_text())
    w = {k: v.get("weight", 0.0) for k, v in led.get("components", {}).items()}
    res.append(
        {
            "trial": "Q12",
            "status": "UNMEASURED",
            "p": None,
            "skill": False,
            "reason": f"{sum(v > 0 for v in w.values())} of {len(w)} weights in ml/component_skill_ledger.json "
            "are non-zero, measured on data/XAUUSD_40Y.csv with strategy signals this lane does not "
            "reproduce on the dev split; not scored here (p = 1)",
            "weights": w,
        }
    )

    R.finalize(res, ledger=a.ledger, sources=sources)
    out = {
        "sources_h1_sha256": sources,
        "frozen_test_start": "2024-07-10",
        "spec": SPEC.as_dict(),
        "code_sha256": R.code_sha(),
        "trials": res,
        "diagnostics": extra,
    }
    a.out.write_text(json.dumps(out, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    for r in res:
        print(
            r["trial"],
            r["status"],
            r.get("accuracy"),
            r.get("baseline"),
            r.get("auc_ci_low"),
            r.get("sharpe_candidate_daily"),
            r.get("p"),
            r.get("p_holm"),
            r.get("dsr"),
            r.get("verdict"),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
