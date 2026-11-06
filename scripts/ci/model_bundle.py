#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Validate approved multi-instrument training inputs and candidate bundles."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Sequence

INITIAL_SYMBOLS = (
    "XAUUSD",
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "AUDUSD",
    "USDCHF",
    "BTC/USD",
    "ETH/USD",
)


@dataclass(frozen=True)
class ApprovedSource:
    symbol: str
    path: Path
    source: str
    source_symbol: str
    sha256: str
    first_timestamp_utc: str
    last_timestamp_utc: str
    rows: int


def _parse_utc_datetime(value: object, *, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid ISO-8601 timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _parse_utc_date(value: object, *, field: str) -> date:
    return _parse_utc_datetime(value, field=field).date()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_csv(path: Path, expected_symbol: str) -> tuple[str, str, int]:
    opener = gzip.open if path.suffix == ".gz" else open
    timestamps: list[str] = []
    seen: set[str] = set()
    previous_timestamp: datetime | None = None
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"timestamp_utc", "symbol", "open", "high", "low", "close", "volume"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"approved source {path.name} is missing required OHLCV columns")
        for line_number, row in enumerate(reader, start=2):
            if row.get("symbol") != expected_symbol:
                raise ValueError(
                    f"approved source {path.name} contains symbol "
                    f"{row.get('symbol')!r}, expected {expected_symbol!r}"
                )
            timestamp = row.get("timestamp_utc", "")
            parsed_timestamp = _parse_utc_datetime(
                timestamp, field=f"{path.name}:{line_number}:timestamp_utc"
            )
            normalized_timestamp = parsed_timestamp.isoformat()
            if normalized_timestamp in seen:
                raise ValueError(f"approved source {path.name} contains duplicate timestamps")
            if previous_timestamp is not None and parsed_timestamp <= previous_timestamp:
                raise ValueError(f"approved source {path.name} timestamps are not strictly increasing")
            seen.add(normalized_timestamp)
            previous_timestamp = parsed_timestamp
            prices: dict[str, float] = {}
            for name in ("open", "high", "low", "close"):
                try:
                    prices[name] = float(row[name])
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"approved source {path.name} has invalid {name} at row {line_number}"
                    ) from exc
                if not math.isfinite(prices[name]):
                    raise ValueError(
                        f"approved source {path.name} has non-finite {name} at row {line_number}"
                    )
            if (
                prices["high"] < max(prices["open"], prices["close"], prices["low"])
                or prices["low"] > min(prices["open"], prices["close"], prices["high"])
            ):
                raise ValueError(
                    f"approved source {path.name} has inconsistent OHLC at row {line_number}"
                )
            try:
                volume = float(row["volume"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"approved source {path.name} has invalid volume at row {line_number}"
                ) from exc
            if not math.isfinite(volume) or volume < 0:
                raise ValueError(
                    f"approved source {path.name} has invalid volume at row {line_number}"
                )
            timestamps.append(normalized_timestamp)
    if not timestamps:
        raise ValueError(f"approved source {path.name} is empty")
    return timestamps[0], timestamps[-1], len(timestamps)


def approved_daily_sources(
    manifest_path: Path,
    *,
    as_of: str | date | None = None,
    max_age_days: int = 30,
    minimum_history_years: int = 6,
    expected_symbols: Sequence[str] = INITIAL_SYMBOLS,
) -> dict[str, ApprovedSource]:
    """Load only manifest-approved D1 exports and verify identity, quality, and age."""
    manifest_path = Path(manifest_path).resolve(strict=True)
    approved_root = manifest_path.parent.resolve(strict=True)
    repo_root = approved_root.parent.parent
    if max_age_days <= 0 or minimum_history_years <= 0:
        raise ValueError("freshness and history limits must be positive")
    if isinstance(as_of, str):
        today = date.fromisoformat(as_of)
    elif isinstance(as_of, date):
        today = as_of
    else:
        today = datetime.now(timezone.utc).date()

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"approved-source manifest is unreadable: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("exports"), list):
        raise ValueError("approved-source manifest must contain an exports list")

    approved_mapping = manifest.get("approved_sources")
    if not isinstance(approved_mapping, dict):
        raise ValueError("approved-source manifest has no approved_sources mapping")

    result: dict[str, ApprovedSource] = {}
    for raw in manifest["exports"]:
        if (
            not isinstance(raw, dict)
            or raw.get("source_kind") != "source"
            or raw.get("timeframe") != "D1"
        ):
            continue
        symbol = raw.get("canonical_symbol")
        source_name = raw.get("source")
        source_symbol = raw.get("source_symbol")
        relative_path = raw.get("path")
        validation = raw.get("validation")
        digest = raw.get("sha256")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (symbol, source_name, source_symbol, relative_path)
        ):
            raise ValueError("approved D1 entry is missing symbol, source, source_symbol, or path")
        if symbol in result:
            raise ValueError(f"approved-source manifest contains duplicate D1 symbol {symbol}")
        if source_name not in approved_mapping or symbol not in approved_mapping[source_name]:
            raise ValueError(
                f"{symbol} from {source_name} is not in the manifest's approved source list"
            )
        if not isinstance(validation, dict) or validation.get("valid") is not True:
            raise ValueError(f"{symbol} approved source validation is not true")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError(f"{symbol} approved source has no valid SHA-256")
        try:
            int(digest, 16)
        except ValueError as exc:
            raise ValueError(f"{symbol} approved source SHA-256 is malformed") from exc

        source_path = (repo_root / relative_path).resolve(strict=True)
        if not source_path.is_relative_to(approved_root) or not source_path.is_file():
            raise ValueError(f"{symbol} source path escapes the approved-source directory")
        actual_digest = _sha256_file(source_path)
        if actual_digest != digest:
            raise ValueError(f"{symbol} source SHA-256 mismatch")

        first, last, rows = _validate_csv(source_path, symbol)
        manifest_first = validation.get("first_timestamp_utc")
        manifest_last = validation.get("last_timestamp_utc")
        normalized_manifest_first = _parse_utc_datetime(
            manifest_first, field=f"{symbol}:first_timestamp_utc"
        ).isoformat()
        normalized_manifest_last = _parse_utc_datetime(
            manifest_last, field=f"{symbol}:last_timestamp_utc"
        ).isoformat()
        if (
            first != normalized_manifest_first
            or last != normalized_manifest_last
            or rows != validation.get("rows")
        ):
            raise ValueError(f"{symbol} source contents do not match manifest validation metadata")
        first_date = _parse_utc_date(first, field=f"{symbol}:first_timestamp_utc")
        last_date = _parse_utc_date(last, field=f"{symbol}:last_timestamp_utc")
        if (today - last_date).days > max_age_days:
            raise ValueError(f"{symbol} source freshness gate failed: last bar {last_date}")
        if last_date > today:
            raise ValueError(f"{symbol} source last bar is in the future: {last_date}")
        if (last_date - first_date).days < minimum_history_years * 365:
            raise ValueError(
                f"{symbol} source must contain at least {minimum_history_years} years of history"
            )
        result[symbol] = ApprovedSource(
            symbol=symbol,
            path=source_path,
            source=source_name,
            source_symbol=source_symbol,
            sha256=actual_digest,
            first_timestamp_utc=first,
            last_timestamp_utc=last,
            rows=rows,
        )

    expected = set(expected_symbols)
    if set(result) != expected:
        missing = sorted(expected - set(result))
        extra = sorted(set(result) - expected)
        raise ValueError(f"approved D1 symbol set mismatch: missing={missing}, extra={extra}")
    return result


def validate_candidate_bundle(
    candidate_root: Path,
    expected_symbols: Sequence[str],
    expected_source_hashes: dict[str, str],
) -> tuple[bool, str]:
    """Require one non-empty, provenance-matched artifact per configured symbol."""
    candidate_root = Path(candidate_root)
    found: dict[str, dict[str, Any]] = {}
    if not candidate_root.is_dir():
        return False, f"candidate root is missing: {candidate_root}"
    for meta_path in candidate_root.glob("*/advanced_oos_meta.json"):
        artifact = meta_path.parent / "advanced_oos.pkl"
        if meta_path.parent.is_symlink() or meta_path.is_symlink() or artifact.is_symlink():
            return False, f"candidate bundle contains a symlink: {meta_path.parent.name}"
        if not meta_path.resolve().is_relative_to(candidate_root.resolve()):
            return False, f"candidate metadata escapes bundle root: {meta_path.parent.name}"
        try:
            metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False, f"candidate metadata is unreadable: {meta_path.parent.name}"
        if not isinstance(metadata, dict):
            return False, f"candidate metadata is not an object: {meta_path.parent.name}"
        symbol = metadata.get("symbol")
        if not isinstance(symbol, str) or not symbol:
            return False, f"candidate symbol is missing: {meta_path.parent.name}"
        if symbol in found:
            return False, f"duplicate candidate symbol: {symbol}"
        if not artifact.is_file() or artifact.stat().st_size == 0:
            return False, f"candidate artifact is missing or empty: {symbol}"
        expected_source_hash = expected_source_hashes.get(symbol)
        if not isinstance(expected_source_hash, str) or len(expected_source_hash) != 64:
            return False, f"approved source digest is missing or malformed: {symbol}"
        if metadata.get("source_sha256") != expected_source_hash:
            return False, f"candidate source provenance mismatch: {symbol}"
        if metadata.get("artifact_sha256") != _sha256_file(artifact):
            return False, f"candidate artifact SHA-256 mismatch: {symbol}"
        found[symbol] = metadata
    expected = set(expected_symbols)
    if set(found) != expected:
        return (
            False,
            f"candidate symbol set mismatch: missing={sorted(expected - set(found))}, "
            f"extra={sorted(set(found) - expected)}",
        )
    return True, "candidate bundle is complete"
