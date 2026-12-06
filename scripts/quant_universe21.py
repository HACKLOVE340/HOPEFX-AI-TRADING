"""Run pre-registered U1-U4 once (docs/ai/research/QUANT_UNIVERSE21_2026-11-30.md)."""

from __future__ import annotations

import json
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

from ml.benchmark import premia as P
from ml.benchmark import research as R
from ml.benchmark.harness import BenchmarkSpec
from ml.validation import trial_ledger
from ml.validation.selection_bias import SharpeTest, probabilistic_sharpe

SPEC = BenchmarkSpec()
CLASSES = {
    "FX": ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD"],
    "metals": ["XAUUSD", "XAGUSD", "COPPER"],
    "crypto": ["BTCUSD", "ETHUSD"],
    "indices": ["SPX500", "US2000", "DE30", "UK100", "EU50"],
    "rates": ["US2Y", "US10Y", "US30Y"],
    "energy": ["WTI", "BRENT", "NATGAS"],
}


def main() -> int:
    import trend_lane_artifacts as T

    C = T.closes()
    assert sorted(C.columns) == sorted(s for v in CLASSES.values() for s in v)
    a1, a2 = P.tsmom(C, 12), P.macd_trend(C)
    books = {
        "U1_TSMOM12_21": a1,
        "U2_TSMOM12_21_VTro": P.reduce_only_cov_overlay(a1, C, 0.10),
        "U3_MACD_21": a2,
        "U4_MACD_21_VTro": P.reduce_only_cov_overlay(a2, C, 0.10),
    }
    res = []
    for tid, w in books.items():
        r, sleeve, turn = P.portfolio(w, C)
        d = r.index.to_numpy()
        bt = R.date_block_bootstrap(r.to_numpy(), d, block=SPEC.block_dates, n_boot=SPEC.n_boot, seed=SPEC.seed)
        psr = probabilistic_sharpe(r.tolist(), autocorrelation_adjusted=True)
        per_class = {k: P.stats(sleeve[v].mean(axis=1, skipna=True).dropna())["sharpe_ann"] for k, v in CLASSES.items()}
        res.append(
            {
                "trial": tid,
                "status": "MEASURED" if bt else "UNMEASURED",
                "p": bt["p"] if bt else None,
                "diff": bt,
                "skill": None,
                "_returns": r.to_numpy(),
                **P.stats(r),
                "turnover_daily": float(turn.mean()),
                "psr": psr.value if isinstance(psr, SharpeTest) else None,
                "per_class_sharpe_ann": per_class,
                "start": str(r.index.min().date()),
                "end": str(r.index.max().date()),
            }
        )
    R.finalize(res, ledger=REPO / trial_ledger.DEFAULT_LEDGER, sources={"universe": "21", "round": "U"})
    (REPO / ".cache/quant-universe21.json").write_text(
        json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    )
    for r in res:
        print(
            r["trial"],
            r["start"],
            r["end"],
            round(r["sharpe_ann"], 3),
            round(r["max_drawdown_logret"], 2),
            round(r["turnover_daily"], 3),
            r["psr"],
            r["p"],
            r["p_holm"],
            r["dsr"],
            r.get("dsr_n_trials"),
            r["verdict"],
        )
        print("   ", {k: round(v, 2) for k, v in r["per_class_sharpe_ann"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
