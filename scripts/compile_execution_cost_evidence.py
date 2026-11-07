#!/usr/bin/env python3
"""Compile real account-specific quote/fill JSONL into Arena execution-costs.json.

The input must come from authorized venue/account evidence. This tool rejects
placeholder IDs, simulator labels, malformed rows, duplicate observations, and
fewer than 30 observations per required venue. It never fabricates fills.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from datetime import UTC, datetime
from pathlib import Path

VENUES = ("Coinbase Exchange", "Dukascopy")
REQUIRED = (
    "schema_version",
    "observation_id",
    "venue",
    "account_reference",
    "observed_at_utc",
    "instrument",
    "side",
    "requested_quantity",
    "reference_quote",
    "fill_price",
    "order_status",
    "currency",
    "source_reference",
)


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def quantile(values: list[float], q: float) -> float:
    values = sorted(values)
    if not values:
        fail("no slippage values")
    pos = (len(values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return values[lo]
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path, help="JSONL observations from authorized account/venue evidence")
    parser.add_argument("output", type=Path, help="execution-costs.json output")
    parser.add_argument("--fee-schedule-source", required=True)
    parser.add_argument("--account-type", required=True)
    parser.add_argument("--account-currency", default="USD")
    parser.add_argument(
        "--review-only",
        action="store_true",
        help="compile a clearly marked non-evidence sample; bypasses placeholder rejection and never satisfies Arena readiness",
    )
    args = parser.parse_args()

    if not args.input.is_file():
        fail(f"missing input {args.input}")
    observations: list[dict] = []
    seen: set[str] = set()
    for line_no, line in enumerate(args.input.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            fail(f"line {line_no}: invalid JSON: {exc}")
        if not isinstance(row, dict):
            fail(f"line {line_no}: observation must be an object")
        missing = [key for key in REQUIRED if key not in row]
        if missing:
            fail(f"line {line_no}: missing {missing}")
        oid = str(row["observation_id"])
        if oid in seen:
            fail(f"line {line_no}: duplicate observation_id {oid}")
        seen.add(oid)
        if not args.review_only and any(
            "REPLACE_" in str(row.get(key, "")) or "SIMULAT" in str(row.get(key, "")).upper()
            for key in ("observation_id", "account_reference", "source_reference", "notes")
        ):
            fail(f"line {line_no}: placeholder/simulator marker is not evidence")
        if row["venue"] not in VENUES:
            fail(f"line {line_no}: unsupported venue {row['venue']!r}")
        if row["order_status"] not in {"FILLED", "PARTIALLY_FILLED"}:
            continue
        try:
            datetime.fromisoformat(str(row["observed_at_utc"]).replace("Z", "+00:00"))
            ref = float(row["reference_quote"])
            fill = float(row["fill_price"])
            requested = float(row["requested_quantity"])
            filled = float(row.get("filled_quantity") or 0)
        except (TypeError, ValueError) as exc:
            fail(f"line {line_no}: invalid numeric/timestamp field: {exc}")
        if ref <= 0 or fill <= 0 or requested <= 0 or filled <= 0 or filled > requested:
            fail(f"line {line_no}: invalid quote/fill quantities or prices")
        side = str(row["side"]).upper()
        if side not in {"BUY", "SELL"}:
            fail(f"line {line_no}: side must be BUY or SELL")
        slippage_bps = ((fill - ref) if side == "BUY" else (ref - fill)) / ref * 10_000
        row = dict(row)
        row["slippage_bps"] = slippage_bps
        observations.append(row)

    counts = {venue: sum(row["venue"] == venue for row in observations) for venue in VENUES}
    if not args.review_only and any(counts[venue] < 30 for venue in VENUES):
        fail(f"need at least 30 filled observations per venue; counts={counts}")
    all_slippage = [float(row["slippage_bps"]) for row in observations]
    calibration = {
        "mean_slippage_bps": statistics.fmean(all_slippage),
        "median_slippage_bps": statistics.median(all_slippage),
        "p95_slippage_bps": quantile(all_slippage, 0.95),
        "p99_slippage_bps": quantile(all_slippage, 0.99),
        "sample_count": len(all_slippage),
        "method": "signed execution slippage versus captured reference quote; BUY=(fill-quote)/quote, SELL=(quote-fill)/quote",
    }
    payload = {
        "schema_version": 1,
        "simulation_only": args.review_only,
        "status": "review-only-sample" if args.review_only else "complete",
        "venue": "Coinbase Exchange + Dukascopy",
        "venues": list(VENUES),
        "account_type": args.account_type,
        "account_currency": args.account_currency,
        "account_specific": not args.review_only,
        "effective_date": datetime.now(UTC).isoformat(),
        "fee_schedule_source": args.fee_schedule_source,
        "quote_fill_observations": observations,
        "observations_by_venue": counts,
        "calibration_status": "review-only" if args.review_only else "complete",
        "calibration": calibration,
        "input_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
        "financing": {"status": "not supplied"},
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "review_only": args.review_only,
        "readiness_note": "Synthetic review output; not account evidence and must not replace the Arena execution-cost artifact."
        if args.review_only
        else None,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "observations": len(observations),
                "observations_by_venue": counts,
                "calibration": calibration,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
