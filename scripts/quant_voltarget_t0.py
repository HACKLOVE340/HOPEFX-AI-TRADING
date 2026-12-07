"""Run pre-registered T0/T0b once (QUANT_VOLTARGET_REDUCE_ONLY_2026-11-30.md).

Usage: python scripts/quant_voltarget_t0.py --raw-dir <approved raw dir> --mirror .cache/hf-data
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from ml.benchmark import premia as P
from ml.benchmark import research as R
from ml.benchmark.data import FROZEN_TEST_START_TS, daily_from_h1, load_h1
from ml.benchmark.harness import DEFAULT_SYMBOLS, BenchmarkSpec
from ml.validation import trial_ledger

SPEC = BenchmarkSpec()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", type=Path, required=True)
    ap.add_argument("--mirror", type=Path, required=True)
    ap.add_argument("--ledger", type=Path, default=REPO / trial_ledger.DEFAULT_LEDGER)
    ap.add_argument("--out", type=Path, default=REPO / ".cache/quant-voltarget-t0.json")
    a = ap.parse_args()

    closes, sources = {}, {}
    for sym in DEFAULT_SYMBOLS:
        b = load_h1(sym, raw_dir=a.raw_dir)
        closes[sym], sources[sym] = daily_from_h1(b)[0]["close"], f"approved:{b.sha256}"
    b = R.load_mirror_h1("XAGUSD", a.mirror)
    closes["XAGUSD"], sources["XAGUSD"] = daily_from_h1(b)[0]["close"], f"bunqi-mirror:{b.sha256}"
    C = pd.DataFrame(closes).sort_index()
    assert C.index.max() < FROZEN_TEST_START_TS

    base, _, tb = P.portfolio(P.equal_risk(C), C)
    cands = {
        "T0_VolTarget_clip01_vs_EqualRisk": P.equal_risk(C, 0.10, clip_hi=1.0),
        "T0b_VolTargetCov_clip01_vs_EqualRisk": P.equal_risk_cov_target(C, 0.10),
    }
    res = []
    for k, w in cands.items():
        c, _, tc = P.portfolio(w, C)
        j = pd.concat([c, base], axis=1, join="inner").dropna()
        r = R.score_returns_diff(k, j.iloc[:, 0].to_numpy(), j.iloc[:, 1].to_numpy(), j.index.to_numpy(), SPEC)
        cs, bs = P.stats(j.iloc[:, 0]), P.stats(j.iloc[:, 1])
        dd_c, dd_b = abs(cs["max_drawdown_logret"]), abs(bs["max_drawdown_logret"])
        r.update(
            candidate=cs,
            baseline=bs,
            turnover_candidate=float(tc.mean()),
            turnover_baseline=float(tb.mean()),
            survives_dd=bool(dd_c <= 0.5 * dd_b),
            survives_sharpe=bool(cs["sharpe_ann"] >= bs["sharpe_ann"]),
        )
        r["survives"] = r["survives_dd"] and r["survives_sharpe"]
        res.append(r)
    R.finalize(res, ledger=a.ledger, sources=sources | {"round": "voltarget-t0"})
    a.out.write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    for r in res:
        print(r["trial"], r.get("p"), r.get("p_holm"), r.get("dsr"), r.get("verdict"), "survives:", r["survives"])
        print("   cand", r["candidate"], "base", r["baseline"])
        print("   turnover", r["turnover_candidate"], r["turnover_baseline"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
