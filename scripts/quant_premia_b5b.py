"""Run the pre-registered B5b trial once (QUANT_ROUND5_2026-11-30.md) (QUANT_PREMIA_REPLICATION_2026-11-30.md).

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

    books = {"A1": P.tsmom(C, 12), "A2": P.macd_trend(C), "B3": P.xsmom(C)}
    parts = pd.DataFrame({k: P.portfolio(w, C)[0] for k, w in books.items()})
    r = P.combine_equal_risk(parts)
    d = r.index.to_numpy()
    bt = R.date_block_bootstrap(r.to_numpy(), d, block=SPEC.block_dates, n_boot=SPEC.n_boot, seed=SPEC.seed)
    psr = probabilistic_sharpe(r.tolist(), autocorrelation_adjusted=True)
    res = [
        {
            "trial": "B5b_COMBO_equal_risk_fixed",
            "status": "MEASURED" if bt else "UNMEASURED",
            "p": bt["p"] if bt else None,
            "diff": bt,
            "skill": None,
            "_returns": r.to_numpy(),
            **P.stats(r),
            "psr": psr.value if isinstance(psr, SharpeTest) else None,
            "component_sharpe_ann": {k: P.stats(parts[k])["sharpe_ann"] for k in parts},
        }
    ]
    R.finalize(res, ledger=a.ledger, sources=sources | {"round": "premia-B5b"})
    a.out.with_name("quant-premia-b5b.json").write_text(
        json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    )
    print(res[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
