#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Re-score the committed paper evidence on bars BEFORE the sealed test window.

Why this exists
---------------
``ml/saved_models/paper_evidence.json`` (82 trades, Sharpe 2.88) was produced by
``scripts/run_paper_evidence_campaign.py --start-date 2023-10-24 --model
xgb_horizon5_fs2 --min-confidence 0.55`` over the frozen daily XAUUSD series.
That window runs 2023-10-24 to 2026-10-30. The frozen test split starts on
2024-07-10 (``ml/benchmark/data.py``), so about three quarters of the old
window is sealed and must not be scored. The old ledger also charged the
paper simulator's own slippage, not the measured 4.106 bp, and was compared
with a full-exposure always-long baseline that is not like for like.

What it does
------------
1. Reads the frozen daily bars and DROPS every bar on/after 2024-07-10 before
   any other step. Nothing after the cutoff is kept in memory or scored.
2. Identifies, in order, the old ledger's trades whose entry AND exit bars both
   lie in [2023-10-24, 2024-07-10). A trade is matched to a bar only when its
   recorded mid-to-mid gross return equals the bar's own 5-bar close-to-close
   return (sign by direction) and its entry fill is within 0.2% of that bar's
   close. The first trade that cannot be matched on pre-cutoff bars ends the
   subset; later trades are neither read for returns nor scored.
3. Charges a flat round-trip cost of 4.106 bp (the measured paper cost) and a
   6 bp stress, replacing the simulator's per-trade slippage.
4. Compares against baselines on the same pre-cutoff window and costs:
   * the SAME entry bars forced long (same exposure, direction removed),
   * always long on a 6-bar cadence (hold 5, re-enter next bar: the campaign's
     own maximum cadence),
   * always long from every bar (full exposure, overlapping),
   * buy and hold over the window.

Why this is a re-score and not a fresh replay
---------------------------------------------
The campaign is causal: it decides bar by bar, so the subset of its trades that
close before the cutoff is what a replay stopped at the cutoff would produce
with the same model and features. It is NOT a fresh model run. The environment
this was written in has no xgboost, scikit-learn or scipy (the repository lists
them; installing them needs the owner's go-ahead), so the model was not
re-scored here, and any look-ahead inside the feature builder at the time of
the original run is inherited unchanged.

Usage
-----
    python3 scripts/rescore_paper_evidence_pre_seal.py \
        --out ml/saved_models/paper_evidence_pre_seal_rescore.json
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
LEDGER = REPO / "ml" / "saved_models" / "paper_evidence.json"

SEAL_START = pd.Timestamp("2024-07-10")  # ml/benchmark/data.py frozen test split
OOS_START = pd.Timestamp("2023-10-24")  # xgb_horizon5_fs2 sidecar OOS start
HORIZON = 5
ANNUALIZATION = 10.0  # the gate's fixed factor for a 5-bar horizon
MEASURED_COST_BPS = 4.1061074692682915  # paper_evidence.json summary
STRESS_COST_BPS = 6.0
RETURN_TOL = 2e-4
ENTRY_TOL = 0.002
BOOTSTRAP_DRAWS = 10_000
BOOTSTRAP_SEED = 20261213


def load_pre_seal_bars(path: Path) -> pd.Series:
    """Closes on bars strictly before the sealed window; nothing later is kept."""
    df = pd.read_csv(path, parse_dates=["Date"])
    df = df[df["Date"] < SEAL_START]
    close = df.set_index("Date").sort_index()["close"].astype(float)
    if close.index.max() >= SEAL_START:  # pragma: no cover - defensive
        raise RuntimeError("a sealed bar survived the cutoff filter")
    return close


def match_trades(close: pd.Series, trades: list[dict]) -> tuple[list[dict], int]:
    """Old ledger trades whose entry and exit both fall before the seal."""
    dates = list(close.index)
    values = close.to_numpy().tolist()
    start = dates.index(close.index[close.index >= OOS_START][0])
    last_entry = len(values) - 1 - HORIZON  # exit bar must exist pre-seal
    matched: list[dict] = []
    j0 = start
    for t in trades:
        sign = 1.0 if t["direction"] == "long" else -1.0
        hit = None
        for j in range(j0, last_entry + 1):
            gross = sign * (values[j + HORIZON] / values[j] - 1.0)
            if abs(gross - t["raw_return"]) <= RETURN_TOL and abs(t["entry_price"] / values[j] - 1.0) <= ENTRY_TOL:
                hit = j
                break
        if hit is None:
            break
        matched.append(
            {
                **t,
                "entry_bar": dates[hit].date().isoformat(),
                "exit_bar": dates[hit + HORIZON].date().isoformat(),
                "entry_index": hit,
                "bar_gross_return": sign * (values[hit + HORIZON] / values[hit] - 1.0),
            }
        )
        j0 = hit + HORIZON + 1  # campaign closes at hit+5, then waits a bar
    return matched, start


def stats(returns: list[float]) -> dict:
    n = len(returns)
    if n == 0:
        return {"n": 0}
    mean = sum(returns) / n
    var = sum((r - mean) ** 2 for r in returns) / (n - 1) if n > 1 else 0.0
    std = math.sqrt(var)
    sharpe = mean / std * ANNUALIZATION if std > 0 else 0.0
    per_trade = mean / std if std > 0 else 0.0
    return {
        "n": n,
        "mean_net_return": mean,
        "std_net_return": std,
        "win_rate": sum(1 for r in returns if r > 0) / n,
        "sharpe": sharpe,
        # Lo (2002) SE in the same units as the Sharpe it describes.
        "sharpe_se": ANNUALIZATION * math.sqrt((1 + per_trade**2 / 2) / n),
        "t_stat_mean": mean / (std / math.sqrt(n)) if std > 0 else 0.0,
    }


def bootstrap_mean_ci(returns: list[float]) -> list[float]:
    if len(returns) < 2:
        return [float("nan"), float("nan")]
    rng = random.Random(BOOTSTRAP_SEED)
    n = len(returns)
    means = sorted(sum(rng.choice(returns) for _ in range(n)) / n for _ in range(BOOTSTRAP_DRAWS))
    return [means[int(0.025 * BOOTSTRAP_DRAWS)], means[int(0.975 * BOOTSTRAP_DRAWS) - 1]]


def random_entry_test(entries, start, last_entry, fwd, cost, strat) -> dict:
    """Is the model's ENTRY TIMING better than random long entries?

    Draws the same number of long entries at random from the same window, with
    the campaign's spacing (a new entry no sooner than HORIZON+1 bars after the
    last), and reports how often a random draw's mean matches or beats the
    strategy's. Uniform over all such placements (stars and bars).
    """
    k = len(entries)
    if k == 0:
        return {"n_draws": 0}
    gap = HORIZON + 1
    slots = last_entry - start + 1
    free = slots - gap * (k - 1)
    rng = random.Random(BOOTSTRAP_SEED)
    target = sum(strat) / k
    at_least = 0
    means = []
    for _ in range(BOOTSTRAP_DRAWS):
        picks = sorted(rng.sample(range(free), k))
        idx = [start + p + gap * i for i, p in enumerate(picks)]
        m = sum(fwd(j) - cost for j in idx) / k
        means.append(m)
        if m >= target:
            at_least += 1
    means.sort()
    return {
        "n_draws": BOOTSTRAP_DRAWS,
        "random_mean_median": means[BOOTSTRAP_DRAWS // 2],
        "random_mean_ci95": [means[int(0.025 * BOOTSTRAP_DRAWS)], means[int(0.975 * BOOTSTRAP_DRAWS) - 1]],
        "p_value_random_at_least_as_good": (at_least + 1) / (BOOTSTRAP_DRAWS + 1),
    }


def run(out: Path | None) -> dict:
    ledger = json.loads(LEDGER.read_text())
    trades = ledger["symbols"][0]["trades"]
    close = load_pre_seal_bars(FROZEN)
    matched, start = match_trades(close, trades)
    values = close.to_numpy().tolist()
    last_entry = len(values) - 1 - HORIZON

    def fwd(j: int) -> float:
        return values[j + HORIZON] / values[j] - 1.0

    results: dict[str, dict] = {}
    for label, bps in (("measured_4.106bp", MEASURED_COST_BPS), ("stress_6bp", STRESS_COST_BPS)):
        c = bps / 10_000.0
        # Same basis as every baseline: the bar's own close-to-close return. The
        # recorded gross return differs from it by under 2e-5 per trade.
        strat = [m["bar_gross_return"] - c for m in matched]
        same_bars_long = [fwd(m["entry_index"]) - c for m in matched]
        cadence = [fwd(j) - c for j in range(start, last_entry + 1, HORIZON + 1)]
        every_bar = [fwd(j) - c for j in range(start, last_entry + 1)]
        bh = values[-1] / values[start] - 1.0 - c
        perm = random_entry_test([m["entry_index"] for m in matched], start, last_entry, fwd, c, strat)
        diff = [a - b for a, b in zip(strat, same_bars_long, strict=True)]
        results[label] = {
            "round_trip_cost_bps": bps,
            "strategy": {**stats(strat), "mean_ci95_bootstrap": bootstrap_mean_ci(strat)},
            "same_entry_bars_forced_long": stats(same_bars_long),
            "strategy_minus_forced_long_per_trade": {
                **stats(diff),
                "mean_ci95_bootstrap": bootstrap_mean_ci(diff),
                "note": "Non-zero only on short trades; isolates what the model's direction added.",
            },
            "random_long_entries_same_count": perm,
            "always_long_6bar_cadence": stats(cadence),
            "always_long_every_bar_overlapping": stats(every_bar),
            "buy_and_hold_window_return_net": bh,
            "strategy_compounded_return": math.prod(1 + r for r in strat) - 1,
        }

    old_n = len(trades)
    report = {
        "evidence_kind": "pre_seal_rescore_of_realized_paper_trades",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "recorder_script": "scripts/rescore_paper_evidence_pre_seal.py",
        "source_ledger": "ml/saved_models/paper_evidence.json",
        "source_ledger_unchanged": True,
        "model_file": ledger.get("model_file"),
        "model_sha256": ledger.get("model_sha256"),
        "model_registry_name": "xgb_horizon5_fs2",
        "model_state": "staging, paper-only (not the quarantined xgb_horizon5_v3)",
        "bars_file": "data/frozen/XAUUSD_40Y_frozen.csv",
        "old_window": {
            "start": "2023-10-24",
            "end": "2026-10-30",
            "bars": 764,
            "bars_before_seal": int((close.index >= OOS_START).sum()),
            "share_inside_sealed_window": round(1 - int((close.index >= OOS_START).sum()) / 764, 4),
            "trades": old_n,
        },
        "new_window": {
            "start": close.index[start].date().isoformat(),
            "end_exclusive": SEAL_START.date().isoformat(),
            "last_bar_read": close.index.max().date().isoformat(),
            "bars": len(values) - start,
            "sealed_bars_read": 0,
        },
        "trades_matched_pre_seal": len(matched),
        "trades_not_scored": old_n - len(matched),
        "long_share_pre_seal": (sum(1 for m in matched if m["direction"] == "long") / len(matched))
        if matched
        else None,
        "matching_rule": (
            f"entry/exit bars both before {SEAL_START.date()}; recorded gross return within "
            f"{RETURN_TOL} of the bar's 5-bar close-to-close return and entry fill within "
            f"{ENTRY_TOL:.1%} of the bar's close"
        ),
        "results": results,
        "trades": [
            {k: m[k] for k in ("entry_bar", "exit_bar", "direction", "raw_return", "bar_gross_return")} for m in matched
        ],
        "limitations": [
            "A re-score of the trades the original causal campaign made, not a fresh model run: "
            "xgboost, scikit-learn and scipy are not installed here, and installing what the "
            "project lists needs the owner's go-ahead.",
            "Any look-ahead in the feature builder at the time of the original run is inherited.",
            "The model's OOS window began 2023-10-24, so only ~8.5 months of out-of-sample, "
            "pre-seal bars exist; the sample is small and its confidence intervals are wide.",
            "Model selection for xgb_horizon5_fs2 used an evaluation window that runs into the "
            "sealed period; this file does not undo that.",
            "Paper fills are simulated; a flat round-trip cost replaces the simulator's slippage.",
        ],
    }
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    r = run(args.out)
    print(f"matched pre-seal trades: {r['trades_matched_pre_seal']} of {r['old_window']['trades']}")
    for label, block in r["results"].items():
        s = block["strategy"]
        fl = block["same_entry_bars_forced_long"]
        cad = block["always_long_6bar_cadence"]
        print(
            f"{label}: strategy mean {s['mean_net_return']:.5f} sharpe {s['sharpe']:.2f} "
            f"(SE {s['sharpe_se']:.2f}) CI {s['mean_ci95_bootstrap']} | forced-long mean "
            f"{fl['mean_net_return']:.5f} sharpe {fl['sharpe']:.2f} | 6-bar long mean "
            f"{cad['mean_net_return']:.5f} sharpe {cad['sharpe']:.2f} n {cad['n']} | random p "
            f"{block['random_long_entries_same_count']['p_value_random_at_least_as_good']:.3f} | B&H "
            f"{block['buy_and_hold_window_return_net']:.4f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
