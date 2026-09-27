# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
"""Persist model identity at save time and check it before deserialization.

The manifest lives beside the artifact, outside a SavedModel directory. A
loader never creates or updates a missing entry from bytes it is about to run.
For production promotion the manifest must itself come from a trusted release
or operator workflow; a checksum cannot authenticate a writable manifest.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_MANIFEST = "model_checksums.json"


def _digest(path: Path) -> str:
    """Hash file bytes, or the names and bytes of all regular directory files."""
    digest = hashlib.sha256()
    if path.is_symlink():
        raise ValueError(f"model integrity: symlink is not an artifact: {path}")
    if path.is_file():
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1 << 20), b""):
                digest.update(chunk)
    elif path.is_dir():
        files = sorted(path.rglob("*"))
        if not files:
            raise ValueError(f"model integrity: empty directory: {path}")
        for member in files:
            if member.is_symlink() or (not member.is_file() and not member.is_dir()):
                raise ValueError(f"model integrity: unsafe directory member: {member}")
            name = member.relative_to(path).as_posix().encode("utf-8")
            digest.update(b"d\0" if member.is_dir() else b"f\0")
            digest.update(len(name).to_bytes(8, "big"))
            digest.update(name)
            if member.is_file():
                with member.open("rb") as file:
                    for chunk in iter(lambda: file.read(1 << 20), b""):
                        digest.update(chunk)
    else:
        raise ValueError(f"model integrity: artifact missing: {path}")
    return digest.hexdigest()


def _read_manifest(path: Path) -> dict[str, str]:
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"model integrity: missing or invalid manifest {path}") from exc
    if not isinstance(entries, dict) or not all(
        isinstance(name, str) and isinstance(value, str) and _SHA256.fullmatch(value) for name, value in entries.items()
    ):
        raise ValueError(f"model integrity: invalid manifest entries {path}")
    return entries


def verify_artifact(filepath: str | Path) -> None:
    """Refuse absent, unlisted and mismatched model bytes before any loader runs."""
    path = Path(filepath)
    entries = _read_manifest(path.parent / _MANIFEST)
    expected = entries.get(path.name)
    if expected is None or expected != _digest(path):
        raise ValueError(f"model integrity: no matching SHA-256 for {path}")


def record_artifact(filepath: str | Path) -> None:
    """Record explicitly saved model bytes, without trusting them during load."""
    path = Path(filepath)
    checksum = _digest(path)
    manifest = path.parent / _MANIFEST
    entries = _read_manifest(manifest) if manifest.exists() else {}
    entries[path.name] = checksum
    fd, temporary = tempfile.mkstemp(prefix=".model_checksums_", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(entries, file, indent=2, sort_keys=True)
        Path(temporary).replace(manifest)
    finally:
        Path(temporary).unlink(missing_ok=True)
