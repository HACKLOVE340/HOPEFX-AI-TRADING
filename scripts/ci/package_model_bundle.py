#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Create a deterministic, review-only archive of a validated candidate bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.ci.model_bundle import INITIAL_SYMBOLS, approved_daily_sources, validate_candidate_bundle

_REQUIRED_CANDIDATE_FILES = (
    "advanced_oos.pkl",
    "advanced_oos_meta.json",
    "horizon5_meta.json",
    "horizon5_training_report.json",
)
_OPTIONAL_CANDIDATE_FILES = (
    "advanced_training_report.json",
    "feature_stats.json",
    "feature_importances.json",
    "trade_evidence.json",
)
_HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_RUN_ID = re.compile(r"^[0-9]+$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path, description: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{description} is unreadable: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{description} must be a JSON object")
    return value


def _canonical_symbols(symbols: Sequence[str]) -> tuple[str, ...]:
    if isinstance(symbols, (str, bytes)):
        raise ValueError("expected symbols must be a sequence")
    result = tuple(symbol.strip() for symbol in symbols if isinstance(symbol, str) and symbol.strip())
    if not result or len(set(result)) != len(result) or "XAUUSD" not in result:
        raise ValueError("expected symbols must be unique, non-empty, and include XAUUSD")
    return result


def _candidate_files(candidate_dir: Path, symbol: str, root: Path) -> list[Path]:
    if candidate_dir.is_symlink() or not candidate_dir.is_dir():
        raise ValueError(f"{symbol} candidate directory is missing or symlinked")

    entries = list(candidate_dir.iterdir())
    if any(entry.is_symlink() for entry in entries):
        raise ValueError(f"{symbol} candidate contains a symlink")
    if any(not entry.is_file() for entry in entries):
        raise ValueError(f"{symbol} candidate contains a non-file entry")
    allowed_names = set((*_REQUIRED_CANDIDATE_FILES, *_OPTIONAL_CANDIDATE_FILES))
    unexpected = sorted(entry.name for entry in entries if entry.name not in allowed_names)
    if unexpected:
        raise ValueError(f"{symbol} candidate contains unexpected files: {unexpected}")

    selected: list[Path] = []
    for name in (*_REQUIRED_CANDIDATE_FILES, *_OPTIONAL_CANDIDATE_FILES):
        path = candidate_dir / name
        if name in _REQUIRED_CANDIDATE_FILES and not path.is_file():
            raise ValueError(f"{symbol} candidate is missing required file {name}")
        if not path.exists():
            continue
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError(f"{symbol} candidate file {name} is unsafe")
        if path.stat().st_size == 0:
            raise ValueError(f"{symbol} candidate file {name} is empty")
        selected.append(path)
    return selected


def build_bundle_archive(
    bundle_dir: Path,
    output_path: Path,
    *,
    run_id: str,
    source_commit: str,
    source_manifest: Path,
    expected_symbols: Sequence[str] = INITIAL_SYMBOLS,
) -> dict[str, Any]:
    """Build a reproducible package; it does not sign, promote, or activate it."""
    if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
        raise ValueError("run ID must contain decimal digits only")
    if not isinstance(source_commit, str) or not _COMMIT.fullmatch(source_commit):
        raise ValueError("source commit must be a lowercase 40-character commit SHA")
    symbols = _canonical_symbols(expected_symbols)

    root = Path(bundle_dir).resolve(strict=True)
    if not root.is_dir() or Path(bundle_dir).is_symlink():
        raise ValueError("candidate bundle root must be a real directory")
    output = Path(output_path).resolve(strict=False)
    if output.is_relative_to(root):
        raise ValueError("archive output must be outside the candidate bundle")
    if output.exists() or Path(output_path).is_symlink():
        raise FileExistsError(f"refusing to overwrite existing archive: {output}")

    source_path = Path(source_manifest)
    if source_path.is_symlink() or not source_path.is_file():
        raise ValueError("approved source manifest must be a regular, non-symlink file")
    source_path = source_path.resolve(strict=True)
    _read_json(source_path, "approved source manifest")
    try:
        approved_sources = approved_daily_sources(source_path, expected_symbols=symbols)
    except (OSError, ValueError) as exc:
        raise ValueError(f"approved source validation refused bundle: {exc}") from exc
    valid, reason = validate_candidate_bundle(
        root,
        symbols,
        {symbol: source.sha256 for symbol, source in approved_sources.items()},
    )
    if not valid:
        raise ValueError(f"candidate bundle validation refused archive: {reason}")

    root_entries = list(root.iterdir())
    expected_dirs = {symbol.replace("/", "-") for symbol in symbols}
    actual_dirs = {entry.name for entry in root_entries if entry.is_dir()}
    if any(entry.is_symlink() for entry in root_entries) or any(
        not entry.is_dir() for entry in root_entries
    ) or actual_dirs != expected_dirs:
        raise ValueError(
            "candidate directory set mismatch: "
            f"missing={sorted(expected_dirs - actual_dirs)}, extra={sorted(actual_dirs - expected_dirs)}"
        )

    members: dict[str, bytes] = {}
    member_records: list[dict[str, Any]] = []
    candidate_records: list[dict[str, Any]] = []
    for symbol in symbols:
        candidate_name = symbol.replace("/", "-")
        candidate_dir = root / candidate_name
        files = _candidate_files(candidate_dir, symbol, root)
        metadata_path = candidate_dir / "advanced_oos_meta.json"
        metadata = _read_json(metadata_path, f"{symbol} candidate metadata")
        if metadata.get("symbol") != symbol:
            raise ValueError(f"{symbol} candidate metadata declares a different symbol")

        source_digest = metadata.get("source_sha256")
        artifact_digest = metadata.get("artifact_sha256")
        if not isinstance(source_digest, str) or not _HEX_SHA256.fullmatch(source_digest):
            raise ValueError(f"{symbol} candidate source SHA-256 is missing or malformed")
        if not isinstance(artifact_digest, str) or not _HEX_SHA256.fullmatch(artifact_digest):
            raise ValueError(f"{symbol} candidate artifact SHA-256 is missing or malformed")

        artifact = candidate_dir / "advanced_oos.pkl"
        if _sha256_file(artifact) != artifact_digest:
            raise ValueError(f"{symbol} candidate artifact SHA-256 mismatch")

        candidate_records.append(
            {
                "symbol": symbol,
                "source_sha256": source_digest,
                "artifact_sha256": artifact_digest,
            }
        )
        for path in files:
            archive_name = f"candidates/{candidate_name}/{path.name}"
            data = path.read_bytes()
            members[archive_name] = data
            member_records.append(
                {
                    "path": archive_name,
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )

    source_bytes = source_path.read_bytes()
    members["approved_sources/manifest.json"] = source_bytes
    member_records.append(
        {
            "path": "approved_sources/manifest.json",
            "size": len(source_bytes),
            "sha256": hashlib.sha256(source_bytes).hexdigest(),
        }
    )
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "run_id": run_id,
        "source_commit": source_commit,
        "symbols": list(symbols),
        "candidates": candidate_records,
        "members": sorted(member_records, key=lambda member: member["path"]),
        "status": "candidate_only",
        "authenticated_provenance": False,
        "activation_eligible": False,
    }
    members["bundle-manifest.json"] = (
        json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()

    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=".model-bundle-", suffix=".zip", dir=output.parent)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(
            temporary,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
        ) as archive:
            for name in sorted(members):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(info, members[name])
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--expected-symbols", default=",".join(INITIAL_SYMBOLS))
    args = parser.parse_args(argv)
    symbols = tuple(item.strip() for item in args.expected_symbols.split(",") if item.strip())
    try:
        manifest = build_bundle_archive(
            args.bundle_dir,
            args.output,
            run_id=args.run_id,
            source_commit=args.source_commit,
            source_manifest=args.source_manifest,
            expected_symbols=symbols,
        )
    except (FileExistsError, OSError, ValueError) as exc:
        print(f"Candidate bundle packaging BLOCKED: {exc}", file=sys.stderr)
        return 1
    print(
        f"Packaged review-only candidate bundle run={manifest['run_id']} "
        f"symbols={len(manifest['symbols'])}; no authenticated promotion or activation."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
