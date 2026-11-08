#!/usr/bin/env python3
"""Validate an XAUUSD spot D1 CSV before Arena training.

This validator checks structure and data quality only. It does not certify the
vendor, license, spot-vs-futures identity, or authorization; those provenance
fields must be recorded separately in the source manifest.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

FIELDS = ("timestamp_utc", "open", "high", "low", "close", "volume")


def _open_text(path: Path):
    """Open plain CSV or gzip CSV without changing the canonical row schema."""
    return (
        gzip.open(path, "rt", encoding="utf-8", newline="")
        if path.suffix == ".gz"
        else path.open("r", encoding="utf-8", newline="")
    )


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--max-age-days", type=int, default=30)
    parser.add_argument("--min-rows", type=int, default=500)
    parser.add_argument("--output-manifest", type=Path)
    args = parser.parse_args()
    errors: list[str] = []
    path = args.csv_path
    if not path.is_file():
        fail(errors, f"missing CSV: {path}")
        print("CLEAN XAUUSD SPOT DATA: NOT READY")
        print(*[f"- {e}" for e in errors], sep="\n")
        return 1
    raw = path.read_bytes()
    try:
        with _open_text(path) as handle:
            reader = csv.DictReader(handle)
            source_fields = tuple(reader.fieldnames or ())
            rows = list(reader)
    except (UnicodeDecodeError, csv.Error, OSError) as exc:
        fail(errors, f"invalid UTF-8/CSV: {exc}")
        source_fields = ()
        rows = []
    if not rows:
        fail(errors, "CSV has no data rows")
    missing_fields = set(FIELDS) - set(source_fields)
    if missing_fields:
        fail(errors, f"required columns missing: {', '.join(sorted(missing_fields))}; got {source_fields}")

    parsed: list[tuple[datetime, dict[str, float]]] = []
    seen: set[datetime] = set()
    by_month: dict[str, list[float]] = defaultdict(list)
    flat = 0
    month_mean_matches = 0
    for index, row in enumerate(rows, 2):
        if any(str(row.get(field, "")).startswith("REPLACE_") for field in FIELDS):
            fail(errors, f"line {index}: template placeholder remains")
            continue
        try:
            stamp = datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00")).astimezone(UTC)
            values = {field: float(row[field]) for field in FIELDS[1:]}
        except (KeyError, TypeError, ValueError) as exc:
            fail(errors, f"line {index}: invalid timestamp or numeric field: {exc}")
            continue
        if stamp.hour or stamp.minute or stamp.second or stamp.microsecond:
            fail(errors, f"line {index}: timestamp must be at 00:00:00Z")
        if stamp in seen:
            fail(errors, f"line {index}: duplicate timestamp {stamp.isoformat()}")
        seen.add(stamp)
        if not all(math.isfinite(value) for value in values.values()):
            fail(errors, f"line {index}: non-finite numeric value")
        if any(values[field] <= 0 for field in ("open", "high", "low", "close")):
            fail(errors, f"line {index}: OHLC values must be positive")
        if values["low"] > min(values["open"], values["close"]) or values["high"] < max(
            values["open"], values["close"]
        ):
            fail(errors, f"line {index}: OHLC ordering invalid")
        if values["volume"] < 0:
            fail(errors, f"line {index}: volume must be non-negative")
        parsed.append((stamp, values))
        month = stamp.strftime("%Y-%m")
        by_month[month].append(values["close"])
        if values["open"] == values["high"] == values["low"] == values["close"]:
            flat += 1

    parsed.sort(key=lambda item: item[0])
    for stamp, values in parsed:
        month = stamp.strftime("%Y-%m")
        mean_close = sum(by_month[month]) / len(by_month[month])
        if (
            values["open"] == values["high"] == values["low"] == values["close"]
            and abs(values["close"] - mean_close) / mean_close <= 0.002
        ):
            month_mean_matches += 1
    if len(parsed) < args.min_rows:
        fail(errors, f"only {len(parsed)} rows; need at least {args.min_rows}")
    if parsed and any(left[0] >= right[0] for left, right in zip(parsed, parsed[1:], strict=False)):  # noqa: RUF007 — pairwise would restate the same zip
        fail(errors, "timestamps are not strictly increasing")
    if parsed:
        latest = parsed[-1][0]
        age = (datetime.now(UTC) - latest).total_seconds() / 86400
        if age > args.max_age_days:
            fail(errors, f"latest complete bar is {age:.1f} days old; max is {args.max_age_days}")
    flat_rate = flat / len(parsed) if parsed else 1.0
    mean_rate = month_mean_matches / len(parsed) if parsed else 1.0
    if flat_rate > 0.05:
        fail(errors, f"flat-bar rate {flat_rate:.4f} exceeds 0.05")
    if mean_rate > 0.002:
        fail(errors, f"month-mean match rate {mean_rate:.4f} exceeds 0.002")

    manifest = {
        "schema_version": 1,
        "dataset_path": str(path),
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "source_columns": list(source_fields),
        "rows": len(parsed),
        "first_timestamp_utc": parsed[0][0].isoformat().replace("+00:00", "Z") if parsed else None,
        "last_timestamp_utc": parsed[-1][0].isoformat().replace("+00:00", "Z") if parsed else None,
        "flat_rows": flat,
        "flat_rate": flat_rate,
        "month_mean_matches": month_mean_matches,
        "month_mean_match_rate": mean_rate,
        "instrument": "XAUUSD spot — vendor provenance must be supplied separately",
        "timeframe": "D1",
        "target_horizon_bars": 5,
        "validation_status": "passed" if not errors else "failed",
        "validated_at_utc": datetime.now(UTC).isoformat(),
        "errors": errors,
    }
    if args.output_manifest:
        args.output_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if errors:
        print("CLEAN XAUUSD SPOT DATA: NOT READY")
        print(*[f"- {e}" for e in errors], sep="\n")
        return 1
    print(json.dumps(manifest, indent=2))
    print("CLEAN XAUUSD SPOT DATA: READY FOR TRAINING REVIEW")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
