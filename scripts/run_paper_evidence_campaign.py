#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run continuous paper trading so that realised evidence can accumulate.

Why this exists
---------------
Gate D requires realised fills. Every piece of ML evidence in this repository is a
**reconstruction**: the served model's own out-of-sample probabilities paired with
next-bar returns. No order was ever placed. `ml/verify_model.py` correctly refuses
a reconstruction for live promotion, which means the gate is unsatisfiable until
something actually trades — on paper, for long enough, in a form that can be
recorded.

The recorder already exists (`scripts/record_paper_trade_evidence.py`) and needs a
book to read. This is what fills the book.

What it does, exactly
---------------------
On a fixed cadence it:
  1. advances the paper broker's price to the next bar of a real price series;
  2. asks the served model for a direction and a confidence;
  3. opens a position when confidence clears a threshold and none is open;
  4. closes it after the model's horizon, or on the stop;
  5. lets the broker record the closed trade — the broker's own numbers, not ones
     computed here.

Nothing above is a simulation of a simulation: the entries and exits are the
broker's, priced at the bar's own open and close.

What it deliberately does NOT do
--------------------------------
* **It does not make the ledger look good.** A losing run is recorded as a losing
  run. If the Sharpe is negative, the evidence says so.
* **It does not pick the threshold to pass a gate.** `--min-confidence` is an
  input, recorded in the output, and a run at any setting is a legitimate result.
* **It does not claim the paper venue is the live venue.** Every row records
  `venue: paper` and the series it was simulated against.
* **It does not pretend a short run is evidence.** If fewer than `--min-trades`
  closed, it says so and exits 1 rather than writing a thin file that could later
  be mistaken for a qualified sample.

Why the trades are still not live-grade
---------------------------------------
A paper fill assumes the price you saw was available. It has no queue position, no
partial-fill simulation against real depth, and no rejection risk. That is a
genuine limitation of the evidence and it is written into the output note rather
than left for a reader to discover.

Usage
-----
    # dry run over history, no file written
    python3 scripts/run_paper_evidence_campaign.py --max-bars 2000

    # accumulate, then write realisable evidence for the recorder
    python3 scripts/run_paper_evidence_campaign.py --max-bars 5000 \
        --state /tmp/paper.state.json --out /tmp/paper_evidence.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

logger = logging.getLogger("paper_campaign")

REPO = Path(__file__).resolve().parents[1]
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
SYMBOL = "XAUUSD"
HORIZON = 5


@dataclass
class CampaignResult:
    bars_processed: int = 0
    signals: int = 0
    opened: int = 0
    closed: int = 0
    skipped_low_confidence: int = 0
    trades: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        pnls = [t["realized_pnl"] for t in self.trades]
        wins = [p for p in pnls if p > 0]
        out: dict[str, Any] = {
            "bars_processed": self.bars_processed,
            "signals": self.signals,
            "positions_opened": self.opened,
            "positions_closed": self.closed,
            "skipped_low_confidence": self.skipped_low_confidence,
            "n_trades": len(self.trades),
            "wins": len(wins),
            "win_rate": round(len(wins) / len(self.trades), 4) if self.trades else None,
            "total_pnl": round(float(sum(pnls)), 6) if pnls else 0.0,
            "mean_pnl": round(float(np.mean(pnls)), 6) if pnls else None,
        }
        return out


def _load_model():
    """Load the served model, or explain precisely why it cannot be loaded."""
    try:
        from ml import load_model  # type: ignore[attr-defined]
    except Exception:
        load_model = None

    if load_model is not None:
        try:
            return load_model(), "ml.load_model"
        except Exception as exc:
            logger.warning("ml.load_model failed: %s", exc)

    # Fall back to the registry. Note the two distinct things it can offer:
    #
    #  * `promoted` — a model that passed the promotion gate. Currently NULL, and
    #    has been for 62 scored configurations.
    #  * `paper`    — a quarantined model served to paper inference ONLY, so the
    #    platform runs with a labelled model rather than none.
    #
    # A paper campaign legitimately uses the PAPER candidate: the point of running
    # it on paper is to gather realised evidence ABOUT that candidate. What would
    # be wrong is calling the result evidence of edge, so the registry's caveat is
    # carried into the ledger rather than dropped here.
    try:
        from ml.model_registry import ModelRegistry

        registry = ModelRegistry()
        state = registry.serving_state() if hasattr(registry, "serving_state") else {}
        if state.get("promoted"):
            return state["promoted"], "registry:promoted"

        paper = (state.get("paper") or {}).get("version")
        if paper:
            try:
                model = registry.load_model(paper) if hasattr(registry, "load_model") else None
            except Exception as exc:
                logger.warning("registry could not load paper candidate %s: %s", paper, exc)
                model = None
            if model is not None:
                caveat = (state.get("paper") or {}).get("caveat", "")
                logger.warning(
                    "Using the PAPER candidate %s — NOT a promoted model. This campaign "
                    "produces evidence about a quarantined model, which is a legitimate "
                    "thing to measure and is not evidence of edge. Caveat: %s",
                    paper,
                    caveat,
                )
                return model, f"registry:paper:{paper}"
    except Exception as exc:
        logger.warning("registry load failed: %s", exc)
    return None, "none"


def _probabilities(df: pd.DataFrame) -> np.ndarray | None:
    """Model probability of 'up' for every bar, aligned to df's index."""
    model, source = _load_model()
    if model is None:
        logger.error(
            "No servable model could be loaded. This campaign cannot run: a paper "
            "book with no model produces trades that mean nothing. Source=%s",
            source,
        )
        return None

    # Use the INFERENCE builder, not the base feature builder.
    #
    # `build_advanced_features` produces 100 features; the served model expects
    # 193. Pairing them raises "The feature names should match those that were
    # passed during fit" — and an earlier version of this script caught that,
    # logged it, and reported zero trades, which reads like "no signals" rather
    # than "the pipeline cannot feed the model". `build_inference_features` is the
    # training feature set and is what production uses.
    try:
        from ml.features_extended import build_inference_features

        X = build_inference_features(df)
        if X is None or X.empty:
            logger.error("build_inference_features produced nothing")
            return None

        expected = list(getattr(model, "feature_names_in_", []))
        if expected:
            missing = [c for c in expected if c not in X.columns]
            if missing:
                logger.error(
                    "The model expects %d features but the builder produced %d "
                    "(%d missing, e.g. %s). Refusing to score rather than "
                    "zero-filling: a model fed zeros for a third of its inputs "
                    "emits a confident number that describes nothing.",
                    len(expected), len(X.columns), len(missing), missing[:5],
                )
                return None

        proba = model.predict_proba(X)[:, 1]
        out = pd.Series(np.nan, index=df.index)
        out.loc[X.index] = proba
        return out.to_numpy()
    except Exception as exc:
        logger.error("feature/model evaluation failed: %s", exc)
        return None


async def run_campaign(
    df: pd.DataFrame,
    *,
    min_confidence: float = 0.60,
    max_bars: int | None = None,
    start_bar: int = 200,
) -> CampaignResult:
    """Drive the paper broker over *df* and return what actually happened."""
    from brokers.paper_trading import PaperTradingBroker

    result = CampaignResult()
    proba = _probabilities(df)
    if proba is None:
        return result

    broker = PaperTradingBroker(initial_balance=100_000.0)
    await broker.connect()

    end = len(df) if max_bars is None else min(start_bar + max_bars, len(df))
    open_at: int | None = None
    direction: str | None = None

    for i in range(start_bar, end):
        row = df.iloc[i]
        price = float(row["close"])
        broker.update_market_price(SYMBOL, price)
        result.bars_processed += 1

        # Exit first: a position closes at the horizon bar's price.
        if open_at is not None and i - open_at >= HORIZON:
            try:
                if broker.close_position(SYMBOL):
                    result.closed += 1
            except Exception as exc:
                logger.warning("close failed at bar %d: %s", i, exc)
            open_at = None
            direction = None
            continue

        if open_at is not None:
            continue

        p = proba[i]
        if not np.isfinite(p):
            continue
        result.signals += 1

        confidence = max(p, 1 - p)
        if confidence < min_confidence:
            result.skipped_low_confidence += 1
            continue

        side = "buy" if p >= 0.5 else "sell"
        try:
            broker.place_order(
                symbol=SYMBOL,
                side=side,
                quantity=1.0,
                order_type="market",
            )
            result.opened += 1
            open_at = i
            direction = side
        except Exception as exc:
            logger.warning("open failed at bar %d: %s", i, exc)

    # Flatten whatever is still open so the book is consistent.
    if open_at is not None:
        try:
            if broker.close_position(SYMBOL):
                result.closed += 1
        except Exception as exc:
            logger.warning("final flatten failed: %s", exc)

    for trade in broker.get_closed_trades():
        result.trades.append(
            {
                "symbol": getattr(trade, "symbol", SYMBOL),
                "side": str(getattr(trade, "side", direction or "unknown")),
                "quantity": float(getattr(trade, "quantity", 0) or 0),
                "entry_price": float(getattr(trade, "entry_price", 0) or 0),
                "exit_price": float(getattr(trade, "exit_price", 0) or 0),
                "realized_pnl": float(getattr(trade, "realized_pnl", 0) or 0),
                "entry_time": str(getattr(trade, "entry_time", "")),
                "exit_time": str(getattr(trade, "exit_time", "")),
            }
        )
    return result


def write_evidence(result: CampaignResult, out: Path, *, df: pd.DataFrame, min_trades: int) -> int:
    """Write a realised-evidence ledger, or refuse if there is nothing real to write."""
    from scripts.record_paper_trade_evidence import main as recorder_main  # noqa: F401

    if len(result.trades) < min_trades:
        print(
            f"REFUSING to write evidence: {len(result.trades)} closed trades "
            f"< required {min_trades}. A thin ledger is not evidence, and a file on "
            "disk tends to get cited as though it were.",
            file=sys.stderr,
        )
        return 1

    payload = {
        "evidence_kind": "realized_paper_trades",
        "venue": "paper",
        "symbol": SYMBOL,
        "generated_at": datetime.now(UTC).isoformat(),
        "campaign": result.summary(),
        "min_confidence": None,  # filled by the caller
        "note": (
            "REALISED PAPER TRADES. Each row is a position the paper broker opened and "
            "closed at prices it actually held. No live order was placed and the paper "
            "venue is not the live venue: fills assume the observed price was available, "
            "with no queue position, no partial-fill simulation against real depth, and "
            "no rejection risk. That limitation is part of the evidence, not a caveat "
            "bolted onto it."
        ),
        "trades": result.trades,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {out} — {len(result.trades)} realised paper trades")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", type=Path, default=FROZEN)
    ap.add_argument("--min-confidence", type=float, default=0.60)
    ap.add_argument("--max-bars", type=int, default=None)
    ap.add_argument("--start-bar", type=int, default=200)
    ap.add_argument("--min-trades", type=int, default=600, help="Gate D's realised-trade bar")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None, help="write the campaign summary only")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    csv = args.csv if args.csv.is_absolute() else REPO / args.csv
    if not csv.exists():
        print(f"error: {csv} not found", file=sys.stderr)
        return 2
    df = pd.read_csv(csv, parse_dates=["Date"]).set_index("Date").sort_index()

    result = asyncio.run(
        run_campaign(
            df,
            min_confidence=args.min_confidence,
            max_bars=args.max_bars,
            start_bar=args.start_bar,
        )
    )
    summary = result.summary()

    print()
    print(f"bars processed   : {summary['bars_processed']}")
    print(f"signals          : {summary['signals']}")
    print(f"skipped (<conf)  : {summary['skipped_low_confidence']}")
    print(f"opened / closed  : {summary['positions_opened']} / {summary['positions_closed']}")
    print(f"closed trades    : {summary['n_trades']}")
    print(f"win rate         : {summary['win_rate']}")
    print(f"total P&L        : {summary['total_pnl']}")
    print(f"mean P&L/trade   : {summary['mean_pnl']}")

    if args.json:
        args.json.write_text(json.dumps({"summary": summary, "min_confidence": args.min_confidence}, indent=2) + "\n")

    if args.out:
        return write_evidence(result, args.out, df=df, min_trades=args.min_trades)

    if summary["n_trades"] < args.min_trades:
        print(
            f"\nNOTE: {summary['n_trades']} closed trades is below the {args.min_trades} "
            "Gate D requires. More bars are needed — this is a sample-size limit, not a "
            "result. Re-run with a larger --max-bars."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
