"""Run the pre-registered replication + premia family once (QUANT_PREMIA_REPLICATION_2026-11-30.md).

Usage: python scripts/quant_premia_run.py --raw-dir <approved raw dir> --mirror .cache/hf-data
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
from ml.validation.selection_bias import SharpeTest, probabilistic_sharpe

SPEC = BenchmarkSpec()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", type=Path, required=True)
    ap.add_argument("--mirror", type=Path, required=True)
    ap.add_argument("--ledger", type=Path, default=REPO / trial_ledger.DEFAULT_LEDGER)
    ap.add_argument("--out", type=Path, default=REPO / ".cache/quant-premia.json")
    a = ap.parse_args()

    closes, sources = {}, {}
    for sym in DEFAULT_SYMBOLS:
        b = load_h1(sym, raw_dir=a.raw_dir)
        closes[sym], sources[sym] = daily_from_h1(b)[0]["close"], f"approved:{b.sha256}"
    b = R.load_mirror_h1("XAGUSD", a.mirror)
    closes["XAGUSD"], sources["XAGUSD"] = daily_from_h1(b)[0]["close"], f"bunqi-mirror:{b.sha256}"
    C = pd.DataFrame(closes).sort_index()
    assert C.index.max() < FROZEN_TEST_START_TS

    managed, plain = P.vol_managed(C)
    books = {
        "A1_TSMOM12_MOP2012": P.tsmom(C, 12),
        "A2_MACD_Baz2015": P.macd_trend(C),
        "A4_SMA10_Faber2007": P.faber(C),
        "B1a_TSMOM1": P.tsmom(C, 1),
        "B1b_TSMOM3": P.tsmom(C, 3),
        "B3_XSMOM12": P.xsmom(C),
    }
    rets, sleeves, turns = {}, {}, {}
    for k, w in books.items():
        rets[k], sleeves[k], turns[k] = P.portfolio(w, C)
    rets["A3_managed"], _, turns["A3_managed"] = P.portfolio(managed, C)
    rets["A3_plain"], _, turns["A3_plain"] = P.portfolio(plain, C)
    rets["B4_VT"], _, turns["B4_VT"] = P.portfolio(P.equal_risk(C, 0.10), C)
    rets["B4_ER"], _, turns["B4_ER"] = P.portfolio(P.equal_risk(C), C)
    parts = pd.DataFrame({k: rets[k] for k in ("A1_TSMOM12_MOP2012", "A2_MACD_Baz2015", "B3_XSMOM12")})
    scaled = parts / parts.rolling(252, min_periods=126).std().shift(1)
    rets["B5_COMBO"] = scaled.mean(axis=1, skipna=True).dropna() * 0.01  # unit scale; Sharpe-invariant

    res = []

    def directional(tid, r):
        r = r.dropna()
        d = r.index.to_numpy()
        bt = R.date_block_bootstrap(r.to_numpy(), d, block=SPEC.block_dates, n_boot=SPEC.n_boot, seed=SPEC.seed)
        psr = probabilistic_sharpe(r.tolist(), autocorrelation_adjusted=True)
        out = {
            "trial": tid,
            "status": "MEASURED" if bt else "UNMEASURED",
            "p": bt["p"] if bt else None,
            "diff": bt,
            "skill": None,
            "_returns": r.to_numpy(),
            **P.stats(r),
            "turnover_daily": float(turns.get(tid, pd.Series(dtype=float)).mean()) if tid in turns else None,
            "psr": psr.value if isinstance(psr, SharpeTest) else None,
        }
        if tid in sleeves:
            out["per_symbol_sharpe_ann"] = {s: P.stats(sleeves[tid][s].dropna())["sharpe_ann"] for s in C.columns}
        return out

    for k in (
        "A1_TSMOM12_MOP2012",
        "A2_MACD_Baz2015",
        "A4_SMA10_Faber2007",
        "B1a_TSMOM1",
        "B1b_TSMOM3",
        "B3_XSMOM12",
        "B5_COMBO",
    ):
        res.append(directional(k, rets[k]))
    for k, (c, b) in {
        "A3_VolManaged_MM2017": ("A3_managed", "A3_plain"),
        "B4_VolTarget_vs_EqualRisk": ("B4_VT", "B4_ER"),
    }.items():
        j = pd.concat([rets[c], rets[b]], axis=1, join="inner").dropna()
        r = R.score_returns_diff(k, j.iloc[:, 0].to_numpy(), j.iloc[:, 1].to_numpy(), j.index.to_numpy(), SPEC)
        r.update(
            candidate=P.stats(j.iloc[:, 0]),
            baseline=P.stats(j.iloc[:, 1]),
            turnover_candidate=float(turns[c].mean()),
            # turnover is a pandas Series from w.fillna(0) in premia.portfolio: finite
            turnover_baseline=float(turns[b].mean()),  # healer: ignore
        )
        res.append(r)
    res.append(
        {
            "trial": "B2_FX_carry",
            "status": "UNMEASURED",
            "p": None,
            "skill": None,
            "reason": "no foreign short-rate series held (only US Treasury); carry cannot be computed",
        }
    )
    res.append(
        {
            "trial": "A5_DMN_Lim2019",
            "status": "NOT_RUN",
            "p": None,
            "skill": None,
            "reason": "requires training outside the recorded Gate B scope",
        }
    )
    res.append(
        {
            "trial": "B6_intraday",
            "status": "NOT_RUN",
            "p": None,
            "skill": None,
            "reason": "M1 cache pruned for the 4 GB disk floor; no real spread data",
        }
    )
    R.finalize(res, ledger=a.ledger, sources=sources | {"round": "premia"})
    a.out.write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    for r in res:
        print(
            r["trial"],
            r["status"],
            r.get("sharpe_ann"),
            r.get("max_drawdown_logret"),
            r.get("turnover_daily"),
            r.get("psr"),
            r.get("p"),
            r.get("p_holm"),
            r.get("dsr"),
            r.get("verdict"),
        )
        if "candidate" in r:
            print("   cand", r["candidate"], "base", r["baseline"])
        if "per_symbol_sharpe_ann" in r:
            print("   ", {k: round(v, 2) for k, v in r["per_symbol_sharpe_ann"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
