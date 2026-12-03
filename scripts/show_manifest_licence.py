#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Show the licence evidence the pinned manifest holds for one repository (read-only, no network).

Prints the Hub licence tag, the LICENSE file name, size and sha256 recorded at the pinned
revision, and the distillation flags. With ``--file PATH`` (a local copy of that LICENSE
file) it checks the file's sha256 and length against the manifest and, only when they
match, prints its first 40 lines. A mismatch prints nothing from the file.

Exit codes: 0 ok, 1 manifest or repository error, 2 file missing, unverifiable or mismatching.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
PREVIEW_LINES = 40


def _find(manifest: dict[str, Any], repo_id: str) -> dict[str, Any] | None:
    for key in ("models", "datasets"):
        for rec in manifest.get(key) or []:
            if isinstance(rec, dict) and rec.get("id") == repo_id:
                return rec
    return None


def _flag(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _print_record(rec: dict[str, Any]) -> None:
    print(f"id: {rec['id']}")
    print(f"revision: {rec.get('revision')}")
    print(f"licence (Hub tag): {rec.get('licence')}")
    if "licence_file_read" in rec:
        print(f"licence_file_name: {rec.get('licence_file_name')}")
        print(f"licence_file_read: {_flag(rec['licence_file_read'])}")
        print(f"licence_file_bytes: {rec.get('licence_file_bytes')}")
        print(f"licence_file_sha256: {rec.get('licence_file_sha256')}")
        print(f"distillation_eligible: {_flag(rec.get('distillation_eligible'))}")
        print(f"distillation_block_reason: {rec.get('distillation_block_reason')}")
    else:
        print(f"licence_text_read: {_flag(rec.get('licence_text_read', False))}")
    print(f"download_approved: {_flag(rec.get('download_approved', False))}")


def _verify_file(rec: dict[str, Any], path: Path) -> int:
    if not rec.get("licence_file_read") or not rec.get("licence_file_sha256"):
        print(f"ERROR: {rec['id']} has no licence file evidence in the manifest to check against", file=sys.stderr)
        return 2
    try:
        data = path.read_bytes()
    except OSError as exc:
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        return 2
    digest = hashlib.sha256(data).hexdigest()
    if digest != rec["licence_file_sha256"] or len(data) != rec.get("licence_file_bytes"):
        print(
            f"MISMATCH: {path} is {len(data)} bytes sha256 {digest}; manifest has "
            f"{rec.get('licence_file_bytes')} bytes sha256 {rec['licence_file_sha256']}",
            file=sys.stderr,
        )
        return 2
    print(f"file check: sha256 matches the manifest ({len(data)} bytes)")
    lines = data.decode("utf-8", errors="replace").splitlines(keepends=True)
    print(f"--- first {min(PREVIEW_LINES, len(lines))} of {len(lines)} lines ---")
    sys.stdout.write("".join(lines[:PREVIEW_LINES]))
    if lines and not lines[min(PREVIEW_LINES, len(lines)) - 1].endswith("\n"):
        print()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo_id", help="repository id in the manifest, e.g. Qwen/Qwen3-4B-GGUF")
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--file", type=Path, default=None, help="local copy of the LICENSE file to verify and preview")
    args = ap.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read manifest {args.manifest}: {exc}", file=sys.stderr)
        return 1
    rec = _find(manifest, args.repo_id) if isinstance(manifest, dict) else None
    if rec is None:
        print(f"ERROR: {args.repo_id} is not in the manifest", file=sys.stderr)
        return 1
    _print_record(rec)
    return _verify_file(rec, args.file) if args.file is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
