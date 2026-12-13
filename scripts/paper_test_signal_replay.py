#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Replay committed daily bars through the paper TEST SIGNAL, brokerless.

    PAPER_TEST_SIGNAL_ENABLED=true python scripts/paper_test_signal_replay.py --symbol XAUUSD

THIS IS A PLUMBING CHECK. It drives the real ``PaperTradingBroker`` and
``RiskManager`` with the moving-average-cross test signal
(``execution/paper_test_signal.py``) over committed history and prints what the
paper book holds at the end. The figures it prints are the paper account's
arithmetic on a signal with no measured edge. They are not a backtest result,
not evidence, and must not be shown as performance anywhere.

Only bars before the frozen test split (``ml.benchmark.data.FROZEN_TEST_START``,
2024-07-10) are read; a later ``--end`` is refused. No external broker, no
credentials and no network are used.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def replay_window(symbol: str, end: dt.date | None) -> tuple[dt.date, dt.date]:
    """The bars a replay may read: from the clean-data date to before the frozen split."""
    from ml.benchmark.data import FROZEN_TEST_START
    from ml.cached_series import clean_since

    end = end or FROZEN_TEST_START
    if end > FROZEN_TEST_START:
        raise SystemExit(
            f"--end {end.isoformat()} reaches the frozen test split (from {FROZEN_TEST_START.isoformat()}); refused"
        )
    return clean_since(symbol), end


async def _replay(args: argparse.Namespace) -> dict:
    from brokers.paper_trading import PaperTradingBroker
    from execution.paper_test_signal import PaperTestSignalRunner, bars_from_frame
    from ml.cached_series import load_cached_daily
    from risk.manager import RiskManager

    start, end = replay_window(args.symbol, args.end)
    series = load_cached_daily(args.symbol, since=start, exclude_flat=True)
    frame = series.frame[series.frame.index < dt.datetime.combine(end, dt.time(), tzinfo=dt.UTC)]
    bars = bars_from_frame(frame, args.symbol)

    broker = PaperTradingBroker(
        config={"initial_balance": args.initial_balance, "slippage_model": "zero"},
        user_id="paper-test-signal-replay",
        namespace=f"paper-test-signal-replay:{os.getpid()}",
    )
    broker._redis_state = None  # a replay never writes a shared paper book
    if not await broker.connect():
        raise SystemExit("paper broker refused to connect")
    runner = PaperTestSignalRunner(
        broker,
        RiskManager(),
        args.symbol,
        fast_period=args.fast,
        slow_period=args.slow,
        max_quantity=args.max_quantity,
    )
    for bar in bars:
        await runner.on_bar(bar)
    await runner.close()
    summary = await runner.summary()
    summary["bars"] = len(bars)
    summary["source_file"] = str(series.source.relative_to(_ROOT)) if series.source else None
    summary["window"] = [bars[0].timestamp.date().isoformat(), bars[-1].timestamp.date().isoformat()] if bars else []
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--end", type=dt.date.fromisoformat, default=None)
    parser.add_argument("--fast", type=int, default=10)
    parser.add_argument("--slow", type=int, default=30)
    parser.add_argument("--max-quantity", type=float, default=1.0)
    parser.add_argument("--initial-balance", type=float, default=100_000.0)
    args = parser.parse_args(argv)
    print(json.dumps(asyncio.run(_replay(args)), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
