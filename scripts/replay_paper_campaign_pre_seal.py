#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fresh replay of the paper campaign through xgb_horizon5_fs2, before the seal only.

Companion to ``scripts/rescore_paper_evidence_pre_seal.py``. That script re-scored
the trades the original campaign made; this one runs the model again.

What it does
------------
1. Reads the frozen daily bars and drops every bar on/after 2024-07-10 (the
   frozen test split) before anything else. The feature builder and the model
   never see a later bar.
2. Look-ahead check: builds the inference features on three prefixes of the
   pre-seal series (ending 2023-12-29, 2024-03-28 and 2024-07-09) and compares
   every one of the model's 193 columns, and the model's probabilities, on the
   bars the prefixes share. A feature that reads the future changes when later
   bars are appended.
3. Runs the real campaign (``run_paper_evidence_campaign.run_campaign``, paper
   broker included) over the pre-seal bars from 2023-10-24 at
   ``--min-confidence 0.55``, the setting of the committed ledger.
4. Rebuilds the same decisions from the probabilities with the campaign's own
   rule (enter at a bar's close when confidence clears 0.55 and nothing is
   open, exit at the close five bars later, decide again the bar after), keeps
   only trades whose exit bar is before the seal, and charges a flat round trip
   of 4.106 bp and a 6 bp stress.
5. Compares with the matched-trade re-score and with the same baselines.

Usage
-----
    python3 scripts/replay_paper_campaign_pre_seal.py \
        --out ml/saved_models/paper_evidence_pre_seal_replay.json
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import rescore_paper_evidence_pre_seal as rescore

REPO = Path(__file__).resolve().parents[1]
MODEL_NAME = "xgb_horizon5_fs2"
MIN_CONFIDENCE = 0.55
PREFIX_ENDS = ("2024-01-01", "2024-04-01")  # exclusive; plus the seal itself


def pre_seal_frame() -> pd.DataFrame:
    df = pd.read_csv(rescore.FROZEN, parse_dates=["Date"])
    df = df[df["Date"] < rescore.SEAL_START].set_index("Date").sort_index()
    if df.index.max() >= rescore.SEAL_START:  # pragma: no cover - defensive
        raise RuntimeError("a sealed bar survived the cutoff filter")
    return df


def look_ahead_check(df: pd.DataFrame, model) -> dict:
    """Do features or probabilities on shared bars change when later bars are added?"""
    from ml.features_extended import build_inference_features

    cols = list(model.feature_names_in_)
    full = build_inference_features(df)[cols].astype(float)
    p_full = pd.Series(model.predict_proba(full)[:, 1], index=full.index)
    out = {"model_columns": len(cols), "prefixes": []}
    for end in PREFIX_ENDS:
        part = build_inference_features(df[df.index < end])[cols].astype(float)
        common = part.index.intersection(full.index)
        diff = (full.loc[common] - part.loc[common]).abs()
        col_max = diff.max()
        p_part = pd.Series(model.predict_proba(part)[:, 1], index=part.index)
        out["prefixes"].append(
            {
                "prefix_ends_before": end,
                "bars_compared": int(len(common)),
                "columns_that_change": sorted(col_max[col_max > 1e-9].index.tolist()),
                "max_feature_change": float(np.nanmax(diff.to_numpy())) if len(common) else None,
                "max_probability_change": float((p_full.loc[common] - p_part.loc[common]).abs().max()),
            }
        )
    out["look_ahead_found"] = any(
        p["columns_that_change"] or p["max_probability_change"] > 1e-12 for p in out["prefixes"]
    )
    return out


def decisions(close: np.ndarray, proba: np.ndarray, start: int) -> tuple[list[dict], dict]:
    """The campaign's own entry/exit rule, applied to pre-seal probabilities."""
    trades: list[dict] = []
    open_at = None
    side = 0.0
    counts = {"signals": 0, "skipped_low_confidence": 0, "opened": 0}
    for i in range(start, len(close)):
        if open_at is not None and i - open_at >= rescore.HORIZON:
            trades.append({"entry_index": open_at, "exit_index": i, "sign": side})
            open_at = None
            continue
        if open_at is not None:
            continue
        p = proba[i]
        if not np.isfinite(p):
            continue
        counts["signals"] += 1
        if max(p, 1 - p) < MIN_CONFIDENCE:
            counts["skipped_low_confidence"] += 1
            continue
        open_at, side = i, (1.0 if p >= 0.5 else -1.0)
        counts["opened"] += 1
    # An open position here would need a sealed bar to reach its horizon: not scored.
    counts["open_at_seal_not_scored"] = int(open_at is not None)
    return trades, counts


def run(out: Path | None, *, with_broker: bool = True) -> dict:
    from ml.model_registry import ModelRegistry
    from scripts.run_paper_evidence_campaign import _probabilities, run_campaign

    df = pre_seal_frame()
    close = df["close"].astype(float).to_numpy()
    start = int(df.index.get_loc(df.index[df.index >= rescore.OOS_START][0]))

    registry = ModelRegistry()
    entry = registry.get_version(MODEL_NAME) or {}
    model = registry.load_model(MODEL_NAME)
    model_path = REPO / str(entry.get("file"))
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()

    leak = look_ahead_check(df, model)
    proba = _probabilities(df, MODEL_NAME)
    if proba is None:
        raise RuntimeError("the model could not be scored on the pre-seal bars")
    trades, counts = decisions(close, proba, start)

    broker_check = None
    if with_broker:
        res = asyncio.run(run_campaign(df, min_confidence=MIN_CONFIDENCE, start_bar=start, model_name=MODEL_NAME))
        s = res.summary()
        broker_check = {
            "positions_opened": s["positions_opened"],
            "positions_closed": s["positions_closed"],
            "signals": s["signals"],
            "skipped_low_confidence": s["skipped_low_confidence"],
            "open_errors": s["open_errors"],
            "note": "The campaign flattens any position still open at the last bar; that trade is not scored here.",
        }

    def fwd(j: int) -> float:
        return close[j + rescore.HORIZON] / close[j] - 1.0

    last_entry = len(close) - 1 - rescore.HORIZON
    gross = [t["sign"] * (close[t["exit_index"]] / close[t["entry_index"]] - 1.0) for t in trades]
    results: dict[str, dict] = {}
    for label, bps in (("measured_4.106bp", rescore.MEASURED_COST_BPS), ("stress_6bp", rescore.STRESS_COST_BPS)):
        c = bps / 10_000.0
        strat = [g - c for g in gross]
        forced_long = [fwd(t["entry_index"]) - c for t in trades]
        cadence = [fwd(j) - c for j in range(start, last_entry + 1, rescore.HORIZON + 1)]
        every_bar = [fwd(j) - c for j in range(start, last_entry + 1)]
        results[label] = {
            "round_trip_cost_bps": bps,
            "strategy": {**rescore.stats(strat), "mean_ci95_bootstrap": rescore.bootstrap_mean_ci(strat)},
            "strategy_compounded_return": math.prod(1 + r for r in strat) - 1,
            "same_entry_bars_forced_long": rescore.stats(forced_long),
            "random_long_entries_same_count": rescore.random_entry_test(
                [t["entry_index"] for t in trades], start, last_entry, fwd, c, strat
            ),
            "always_long_6bar_cadence": rescore.stats(cadence),
            "always_long_every_bar_overlapping": rescore.stats(every_bar),
            "buy_and_hold_window_return_net": close[-1] / close[start] - 1.0 - c,
        }

    dates = [d.date().isoformat() for d in df.index]
    rows = [
        {
            "entry_bar": dates[t["entry_index"]],
            "exit_bar": dates[t["exit_index"]],
            "direction": "long" if t["sign"] > 0 else "short",
            "probability_up": float(proba[t["entry_index"]]),
            "gross_return": g,
        }
        for t, g in zip(trades, gross, strict=True)
    ]

    rescored = rescore.run(None)
    old_bars = [(r["entry_bar"], r["exit_bar"], r["direction"]) for r in rescored["trades"]]
    new_bars = [(r["entry_bar"], r["exit_bar"], r["direction"]) for r in rows]

    report = {
        "evidence_kind": "fresh_pre_seal_replay",
        "recorded_at": datetime.now(UTC).isoformat(),
        "recorder_script": "scripts/replay_paper_campaign_pre_seal.py",
        "model_registry_name": MODEL_NAME,
        "model_file": entry.get("file"),
        "model_sha256": digest,
        "model_sha256_matches_registry": digest == entry.get("sha256"),
        "model_state": entry.get("state"),
        "environment": _environment(),
        "bars_file": "data/frozen/XAUUSD_40Y_frozen.csv",
        "window": {
            "start": dates[start],
            "end_exclusive": rescore.SEAL_START.date().isoformat(),
            "last_bar_read": dates[-1],
            "bars": len(close) - start,
            "sealed_bars_read": 0,
        },
        "min_confidence": MIN_CONFIDENCE,
        "decision_counts": counts,
        "broker_campaign_cross_check": broker_check,
        "look_ahead_check": leak,
        "trades_scored": len(rows),
        "long_share": (sum(1 for r in rows if r["direction"] == "long") / len(rows)) if rows else None,
        "probability_up_range_in_window": [float(np.nanmin(proba[start:])), float(np.nanmax(proba[start:]))],
        "comparison_with_matched_trade_rescore": {
            "rescore_file": "ml/saved_models/paper_evidence_pre_seal_rescore.json",
            "rescore_trades": len(old_bars),
            "replay_trades": len(new_bars),
            "identical_entry_exit_and_direction": old_bars == new_bars,
        },
        "results": results,
        "trades": rows,
        "limitations": [
            "Daily bars, paper fills priced at the bar close; a flat round-trip cost replaces any simulated slippage.",
            "Only ~8.5 months of bars are both out of sample for this model and before the seal; the sample is small.",
            "Model selection for xgb_horizon5_fs2 used an evaluation window that runs into the sealed period.",
            "The look-ahead check covers the inference feature builder on pre-seal prefixes only; it cannot see "
            "a leak in how the model was trained.",
        ],
    }
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _environment() -> dict:
    import importlib

    versions = {}
    for name in ("numpy", "pandas", "sklearn", "scipy", "xgboost", "joblib"):
        try:
            versions[name] = importlib.import_module(name).__version__
        except Exception as exc:  # pragma: no cover - reported, not hidden
            versions[name] = f"unavailable: {type(exc).__name__}"
    versions["python"] = sys.version.split()[0]
    return versions


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--no-broker", action="store_true", help="skip the paper-broker cross-check")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    r = run(args.out, with_broker=not args.no_broker)
    print(f"trades scored: {r['trades_scored']}  long share: {r['long_share']}")
    print(f"same trades as rescore: {r['comparison_with_matched_trade_rescore']['identical_entry_exit_and_direction']}")
    print(f"look-ahead found: {r['look_ahead_check']['look_ahead_found']}")
    print(f"broker cross-check: {r['broker_campaign_cross_check']}")
    for label, b in r["results"].items():
        s = b["strategy"]
        print(
            f"{label}: mean {s['mean_net_return']:.5f} sharpe {s['sharpe']:.2f} (SE {s['sharpe_se']:.2f}) "
            f"random p {b['random_long_entries_same_count']['p_value_random_at_least_as_good']:.3f} "
            f"6-bar long {b['always_long_6bar_cadence']['mean_net_return']:.5f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
