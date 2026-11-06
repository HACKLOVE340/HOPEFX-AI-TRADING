from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from scripts.ci.model_bundle import approved_daily_sources, validate_candidate_bundle

pytestmark = pytest.mark.unit


def _write_source(
    root: Path,
    symbol: str,
    *,
    timeframe: str = "D1",
    first_date: str = "2018-01-01",
    last_date: str = "2026-11-01",
) -> tuple[Path, dict]:
    source = root / "ohlcv" / f"{symbol}_{timeframe}.csv.gz"
    source.parent.mkdir(parents=True, exist_ok=True)
    rows = (
        "timestamp_utc,symbol,source,source_symbol,open,high,low,close,volume\n"
        f"{first_date}T00:00:00Z,{symbol},Dukascopy,test,1,2,0.5,1.5,3\n"
        f"{last_date}T00:00:00Z,{symbol},Dukascopy,test,1,2,0.5,1.5,3\n"
    )
    with gzip.open(source, "wt", encoding="utf-8", newline="") as stream:
        stream.write(rows)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    entry = {
        "canonical_symbol": symbol,
        "path": str(source.relative_to(root.parent.parent)),
        "source": "Dukascopy",
        "source_symbol": "test",
        "source_kind": "source",
        "timeframe": timeframe,
        "sha256": digest,
        "validation": {
            "valid": True,
            "first_timestamp_utc": f"{first_date}T00:00:00+00:00",
            "last_timestamp_utc": f"{last_date}T00:00:00+00:00",
            "rows": 2,
            "duplicate_timestamps": 0,
        },
    }
    return source, entry


def _write_manifest(tmp_path: Path, entries: list[dict]) -> Path:
    approved_root = tmp_path / "data" / "approved_sources"
    approved_root.mkdir(parents=True, exist_ok=True)
    path = approved_root / "manifest.json"
    approved_sources: dict[str, list[str]] = {}
    for entry in entries:
        approved_sources.setdefault(entry["source"], []).append(entry["canonical_symbol"])
    path.write_text(
        json.dumps({"approved_sources": approved_sources, "exports": entries}),
        encoding="utf-8",
    )
    return path


def test_approved_daily_sources_verify_hashes_and_reject_unlisted_inputs(tmp_path):
    approved_root = tmp_path / "data" / "approved_sources"
    source, entry = _write_source(approved_root, "EURUSD")
    manifest = _write_manifest(tmp_path, [entry])

    approved = approved_daily_sources(manifest, as_of="2026-11-06", expected_symbols=("EURUSD",))

    assert set(approved) == {"EURUSD"}
    assert approved["EURUSD"].sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        approved_daily_sources(manifest, as_of="2026-11-06", expected_symbols=("EURUSD",))


def test_approved_daily_sources_rejects_stale_or_short_history(tmp_path):
    approved_root = tmp_path / "data" / "approved_sources"
    _, entry = _write_source(approved_root, "EURUSD")
    manifest = _write_manifest(tmp_path, [entry])

    with pytest.raises(ValueError, match="freshness"):
        approved_daily_sources(
            manifest,
            as_of="2026-11-06",
            max_age_days=1,
            expected_symbols=("EURUSD",),
        )

    _, short_history_entry = _write_source(approved_root, "EURUSD", first_date="2024-01-01")
    manifest = _write_manifest(tmp_path, [short_history_entry])
    with pytest.raises(ValueError, match="6 years"):
        approved_daily_sources(manifest, as_of="2026-11-06", expected_symbols=("EURUSD",))


def test_candidate_bundle_requires_exact_symbol_set_and_matching_provenance(tmp_path):
    for symbol in ("EURUSD", "XAUUSD"):
        candidate = tmp_path / symbol
        candidate.mkdir()
        artifact = candidate / "advanced_oos.pkl"
        artifact.write_bytes(f"{symbol}-model".encode())
        (candidate / "advanced_oos_meta.json").write_text(
            json.dumps(
                {
                    "symbol": symbol,
                    "source_sha256": "a" * 64,
                    "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                }
            ),
            encoding="utf-8",
        )

    assert validate_candidate_bundle(
        tmp_path,
        expected_symbols=["EURUSD", "XAUUSD"],
        expected_source_hashes={"EURUSD": "a" * 64, "XAUUSD": "a" * 64},
    ) == (True, "candidate bundle is complete")
    assert (
        validate_candidate_bundle(
            tmp_path,
            expected_symbols=["EURUSD", "XAUUSD", "GBPUSD"],
            expected_source_hashes={"EURUSD": "a" * 64, "XAUUSD": "a" * 64, "GBPUSD": "b" * 64},
        )[0]
        is False
    )
