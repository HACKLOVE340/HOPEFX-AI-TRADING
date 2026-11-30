#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure the always-long baseline the ML claims must be compared against.

The external review's point (c): the 82-trade paper ledger is **76 long and 6
short**, so the strategy is very nearly "be long gold". On a window where gold
rose, almost any long-biased rule makes money. A win rate and a Sharpe computed
without that comparison say nothing about skill.

This script makes the comparison explicit and reproducible, and it states its
own limits, because an unfair baseline is worse than no baseline:

* It holds LONG from EVERY bar in the window, one entry per bar, for the same
  horizon and the same round-trip cost as the gate. That is FULL exposure — much
  more than a strategy that is flat between signals. Its purpose is the opposite
  of flattery: it shows how much of the result is simply gold going up.
* It does NOT model the strategy's actual holding periods or trade count. A
  matched-exposure comparison needs the campaign to emit per-trade entry bars,
  which it does not; that gap is recorded rather than papered over.
* Costs are the gate's 2.5 bps per side. The measured paper cost was 4.106 bps
  per trade, so this baseline is, if anything, generous to itself.

Read the output as: "this is what indiscriminate long exposure to the same
window earned". If the ledger's per-trade mean is not clearly better, the
strategy has demonstrated no skill — which is what the other evidence already
says (accuracy +0.0014 over the majority baseline, AUC CI containing 0.5).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd

FROZEN = REPO_ROOT / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
LEDGER = REPO_ROOT / "ml" / "saved_models" / "paper_evidence.json"


def always_long(frame: pd.DataFrame, horizon: int, cost_bps_per_side: float) -> dict:
    close = frame["close"].astype(float)
    forward = (close.shift(-horizon) / close - 1.0).dropna()
    net = forward - (cost_bps_per_side / 10_000.0) * 2.0
    n = len(net)
    if n < 2:
        # Mean/std/win rate of fewer than two returns are NaN, and `NaN > 0` would
        # report Sharpe 0.0 -- a measured-looking result from no data.
        raise ValueError(f"no forward return to measure: {n} entries for horizon {horizon}")
    mean = float(net.mean())
    std = float(net.std())
    return {
        "n_entries": n,
        "mean_net_return": mean,
        "win_rate": float((net > 0).mean()),  # healer: ignore -- n >= 2 checked above
        "std_net_return": std,
        # Same annualisation the gate uses (factor 10 for a 5-bar horizon), so
        # the two Sharpe figures are comparable at all.
        "sharpe": (mean / std * 10.0) if std > 0 else 0.0,
        "exposure": "always long, one new position every bar",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--start-date", default="2023-10-24", help="the fs2 OOS window start")
    parser.add_argument("--horizon", type=int, default=5)
    parser.add_argument("--cost-bps", type=float, default=2.5, help="per side")
    parser.add_argument("--out", help="write the comparison here as JSON")
    args = parser.parse_args(argv)

    frame = pd.read_csv(FROZEN)
    frame["Date"] = pd.to_datetime(frame["Date"], utc=True)
    window = frame[frame["Date"] >= args.start_date].sort_values("Date").reset_index(drop=True)
    if window.empty:
        print(f"the frozen series has no bars on or after {args.start_date}", file=sys.stderr)
        return 2

    baseline = always_long(window, args.horizon, args.cost_bps)
    report: dict = {
        "measured_at": datetime.now(UTC).isoformat(),
        "basis": "always long from every bar in the window, held for the horizon",
        "window_start": args.start_date,
        "window_bars": len(window),
        "horizon": args.horizon,
        "cost_bps_per_side": args.cost_bps,
        "always_long": baseline,
        "limitations": [
            "Full exposure: one new long every bar, far more than a strategy that is flat between signals.",
            "Does not model the strategy's own holding periods or trade count; the campaign does not emit per-trade entry bars.",
            "Uses the gate's 2.5 bps assumption, which is below the 4.106 bps measured from the paper fills, so this baseline is generous to itself.",
        ],
    }

    if LEDGER.exists():
        ledger = json.loads(LEDGER.read_text())
        summary = ledger.get("summary", {})
        rows = [row for group in ledger.get("symbols", []) for row in group.get("trades", [])]
        report["strategy"] = {
            "source": "ml/saved_models/paper_evidence.json",
            "n_trades": summary.get("n_trades"),
            "mean_net_return": summary.get("mean_net_return"),
            "win_rate": (sum(1 for r in rows if r.get("net_return", 0) > 0) / len(rows) if rows else None),
            "sharpe": summary.get("sharpe"),
            "sharpe_se": summary.get("sharpe_se"),
            "long_share": summary.get("long_share"),
        }
        metrics = [summary.get("mean_net_return")]
        report["same_per_trade_horizon_comparison_possible"] = False
        report["note"] = (
            "The two headline figures are NOT like-for-like and must not be subtracted: the "
            "baseline averages 759 full-exposure entries while the strategy averages 82 "
            "selective ones. They are both reported so a reader can see that the strategy's "
            "per-trade advantage comes with roughly a ninth of the exposure, and that neither "
            "number alone establishes skill."
        )
        report["strategy_mean_net_return_retained"] = metrics[0]

    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + "\n")
        print(f"wrote {args.out}")

    print(f"window {args.start_date}+ : {len(window)} bars, horizon {args.horizon}")
    print(
        f"always long : n={baseline['n_entries']}  mean={100 * baseline['mean_net_return']:.4f}%  "
        f"win={baseline['win_rate']:.4f}  sharpe={baseline['sharpe']:.3f}"
    )
    if "strategy" in report:
        s = report["strategy"]
        print(
            f"strategy    : n={s['n_trades']}  mean={100 * (s['mean_net_return'] or 0):.4f}%  "
            f"win={s['win_rate']:.4f}  sharpe={s['sharpe']:.3f} (SE {s['sharpe_se']:.4f})  "
            f"long share={s['long_share']:.3f}"
        )
        print("NOT like-for-like: different exposure and trade counts. See the JSON's limitations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
