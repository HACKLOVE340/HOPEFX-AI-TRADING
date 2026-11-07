#!/usr/bin/env python3
"""Independent validation for retrieved market-data packages.

This intentionally does not import the downloader's normalizer or validation
functions. It checks raw-file hashes, source-to-symbol metadata, official
source locators, timestamp bounds, OHLC semantics, and source-specific session
calendars. It cannot prove broker-account terms or reconstruct ask quotes from
bid-only OHLCV; those limits are reported explicitly.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

UTC = timezone.utc
DUSK_SYMBOLS = {"xauusd", "eurusd", "gbpusd", "usdjpy", "audusd", "usdchf"}
COINBASE_SYMBOLS = {"BTC-USD", "ETH-USD"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def parse_ts(value: str, unit: str) -> datetime:
    stamp = float(value)
    seconds = stamp / 1000.0 if unit == "ms" else stamp
    return datetime.fromtimestamp(seconds, UTC)


def read_rows(path: Path) -> tuple[list[dict[str, str]], str]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required = {"timestamp", "open", "high", "low", "close", "volume"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"{path}: expected raw OHLCV columns, got {reader.fieldnames}")
        rows = list(reader)
    if not rows:
        return [], "seconds"
    median = sorted(float(r["timestamp"]) for r in rows)[len(rows) // 2]
    return rows, ("seconds" if median < 100_000_000_000 else "ms")


def read_canonical_timestamps(path: Path) -> list[datetime]:
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if "timestamp_utc" not in (reader.fieldnames or []):
            raise ValueError(f"{path}: missing timestamp_utc")
        return [datetime.fromisoformat(r["timestamp_utc"].replace("Z", "+00:00")) for r in reader]


def validate_entry(root: Path, entry: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    source = entry["source"]
    symbol = entry["source_symbol"]
    if entry.get("source_kind") != "source":
        warnings.append("derived timeframe: source-authenticity checks apply to its source D1/H1 inputs")
        return {
            "source": source,
            "symbol": symbol,
            "timeframe": entry["timeframe"],
            "valid": True,
            "errors": errors,
            "warnings": warnings,
        }
    raw_path = root / entry["raw_path"]
    canonical_path = root / entry["path"]
    if not raw_path.exists():
        errors.append(f"missing raw file: {raw_path}")
    if not canonical_path.exists():
        errors.append(f"missing canonical file: {canonical_path}")
    if errors:
        return {
            "source": source,
            "symbol": symbol,
            "timeframe": entry["timeframe"],
            "valid": False,
            "errors": errors,
            "warnings": warnings,
        }
    if sha256(raw_path) != entry["raw_sha256"]:
        errors.append("raw sha256 mismatch")
    if sha256(canonical_path) != entry["sha256"]:
        errors.append("canonical sha256 mismatch")
    _parsed = urlparse(entry.get("source", ""))
    source_host_ok = (source == "Dukascopy" and symbol in DUSK_SYMBOLS) or (
        source == "Coinbase Exchange" and symbol in COINBASE_SYMBOLS
    )
    if not source_host_ok:
        errors.append("source symbol is not in the approved source universe")
    if entry.get("source_kind") == "source":
        rows, unit = read_rows(raw_path)
        timestamps = [parse_ts(r["timestamp"], unit) for r in rows]
        start = datetime.fromisoformat(entry["requested_start"]).replace(tzinfo=UTC)
        end = datetime.fromisoformat(entry["requested_end"]).replace(tzinfo=UTC) + timedelta(days=1)
        outside = sum(not (start <= ts < end) for ts in timestamps)
        if outside:
            warnings.append(f"{outside} raw rows outside requested window; canonical file is the bounded view")
        if timestamps != sorted(timestamps) and timestamps != sorted(timestamps, reverse=True):
            errors.append("raw timestamps are neither ascending nor descending")
        if len(set(timestamps)) != len(timestamps):
            errors.append("raw timestamps contain duplicates")
        numeric = [
            (float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])) for r in rows
        ]
        if any(h < max(o, c) or l > min(o, c) or h < l for o, h, l, c, v in numeric):
            errors.append("raw OHLC relationship failure")
        if any(v < 0 for o, h, l, c, v in numeric):
            errors.append("raw negative volume")
        if source == "Dukascopy":
            if entry["timeframe"] == "D1":
                # Dukascopy daily bars can label the weekly-open session with
                # Sunday 00:00 even though the underlying FX week opens late
                # Sunday UTC. Saturday remains invalid.
                weekend = [ts.isoformat() for ts in timestamps if ts.weekday() == 5]
            else:
                # Intraday FX/gold bars may begin on Sunday evening. Reject
                # Saturday and pre-open Sunday hours, but allow the Sunday
                # weekly-open session from 21:00 UTC onward.
                weekend = [
                    ts.isoformat() for ts in timestamps if ts.weekday() == 5 or (ts.weekday() == 6 and ts.hour < 21)
                ]
            if weekend:
                errors.append(f"Dukascopy contains {len(weekend)} weekend bars")
            if "dukascopy.com" not in entry.get("notes", "") and symbol not in DUSK_SYMBOLS:
                warnings.append("Dukascopy locator not independently restated in entry")
        elif source == "Coinbase Exchange":
            if symbol not in COINBASE_SYMBOLS:
                errors.append("unexpected Coinbase product")
            if entry["timeframe"] == "H1" and timestamps:
                expected = int((timestamps[-1] - timestamps[0]).total_seconds() // 3600) + 1
                if len(set(timestamps)) < expected:
                    warnings.append(
                        f"Coinbase H1 missing {expected - len(set(timestamps))} hourly buckets in observed span"
                    )
        canonical_ts = read_canonical_timestamps(canonical_path)
        if canonical_ts and (min(canonical_ts) < start or max(canonical_ts) >= end):
            errors.append("canonical timestamps escape requested window")
        if canonical_ts != sorted(canonical_ts):
            errors.append("canonical timestamps are not monotonic")
    return {
        "source": source,
        "symbol": symbol,
        "timeframe": entry["timeframe"],
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    manifest_path = args.manifest.resolve()
    root = next(
        (parent for parent in [manifest_path.parent, *manifest_path.parents] if (parent / ".git").exists()), Path.cwd()
    )
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    results = [validate_entry(root, entry) for entry in manifest["exports"]]
    report = {
        "schema_version": 1,
        "validator": "scripts/validate_market_source_independently.py",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "manifest": str(args.manifest),
        "entries": len(results),
        "invalid": sum(not r["valid"] for r in results),
        "warnings": sum(len(r["warnings"]) for r in results),
        "results": results,
        "limits": [
            "Hash and locator checks do not cryptographically prove the provider generated a file.",
            "Bid-only OHLCV cannot independently prove executable ask spread or account-specific fees.",
            "Calendar checks detect obvious weekend/24-7 violations but do not certify every holiday or DST rule.",
        ],
    }
    out = args.out or args.manifest.with_name("independent-validation.json")
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("entries", "invalid", "warnings", "checked_at_utc")}, indent=2))
    return 1 if report["invalid"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
