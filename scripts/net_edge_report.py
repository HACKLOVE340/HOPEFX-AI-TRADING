#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run the canonical HOPEFX Net Edge protocol and emit JSON evidence."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from backtesting.net_edge_runner import NetEdgeRunSpec, NetEdgeRunner

UTC = timezone.utc


def _date(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


async def _run(args: argparse.Namespace) -> dict:
    spec = NetEdgeRunSpec(
        symbol=args.symbol,
        start_date=args.start,
        end_date=args.end,
        initial_capital=args.initial_capital,
        walk_forward_folds=args.walk_forward_folds,
        purge_days=args.purge_days,
    )
    runner = NetEdgeRunner(spec)
    outcomes = await runner.run_all(args.strategy or None)

    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "protocol": {
            "symbol": spec.symbol,
            "start_date": spec.start_date.isoformat(),
            "end_date": spec.end_date.isoformat(),
            "initial_capital": spec.initial_capital,
            "timeframe": spec.timeframe,
            "walk_forward_folds": spec.walk_forward_folds,
            "purge_days": spec.purge_days,
            "cost_multipliers": list(spec.cost_multipliers),
            "slippage_model": spec.slippage_model,
        },
        "summary": {
            "candidates": len(outcomes),
            "pass": sum(item.report.verdict.value == "PASS" for item in outcomes),
            "watch": sum(item.report.verdict.value == "WATCH" for item in outcomes),
            "fail": sum(item.report.verdict.value == "FAIL" for item in outcomes),
            "not_certifiable": sum(item.report.verdict.value == "NOT_CERTIFIABLE" for item in outcomes),
        },
        "candidates": [item.to_dict() for item in outcomes],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--start", type=_date, default=_date("2018-03-26"))
    parser.add_argument("--end", type=_date, default=_date("2026-03-18"))
    parser.add_argument("--initial-capital", type=float, default=100_000.0)
    parser.add_argument("--walk-forward-folds", type=int, default=5)
    parser.add_argument("--purge-days", type=int, default=5)
    parser.add_argument("--strategy", action="append", help="Strategy name; repeat to limit the candidate set")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/net_edge_report.json"),
        help="JSON output path",
    )
    args = parser.parse_args()

    payload = asyncio.run(_run(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    summary = payload["summary"]
    print(
        "Net Edge report: "
        f"{summary['pass']} PASS, {summary['watch']} WATCH, "
        f"{summary['fail']} FAIL, {summary['not_certifiable']} NOT_CERTIFIABLE "
        f"of {summary['candidates']} candidates"
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
