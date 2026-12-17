# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HMAC-signed manifests for model, dataset and adapter artifacts.

A manifest lists each artifact's relative path, sha256, size, source, licence
and creator, and is signed over its canonical JSON. Signing REFUSES without a
key (env `AI_ARTIFACT_SIGNING_KEY`, or an explicit argument): an unsigned
manifest that looks signed is worse than none.

Verification recomputes every hash from disk and reports tampering, size
drift, missing files and a bad signature separately. It never repairs a
mismatch -- the recorded hash is the claim, the file is the evidence. It does
not load or unpickle anything. The runtime check
(`ml/__init__.py::_verify_checksum`, `model_checksums.json`) is unchanged;
this adds provenance fields and authenticity, which that file lacks.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

KEY_ENV = "AI_ARTIFACT_SIGNING_KEY"
MIN_KEY_BYTES = 16
_SCHEMA = 1


class ManifestError(ValueError):
    """The manifest or its inputs are unusable."""


class SigningKeyMissing(ManifestError):
    """No usable signing key; refusing to sign or verify."""


@dataclass(frozen=True)
class ArtifactEntry:
    path: str
    sha256: str
    size: int
    source: str
    licence: str
    created_by: str


@dataclass
class Manifest:
    entries: list[ArtifactEntry]
    created_at: str
    signature: str = ""
    schema: int = _SCHEMA

    def payload(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "created_at": self.created_at,
            "entries": [asdict(e) for e in sorted(self.entries, key=lambda e: e.path)],
        }

    def to_json(self) -> str:
        return json.dumps({**self.payload(), "signature": self.signature}, indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Manifest:
        try:
            data = json.loads(text)
            entries = [ArtifactEntry(**e) for e in data["entries"]]
            return cls(
                entries=entries,
                created_at=str(data["created_at"]),
                signature=str(data.get("signature", "")),
                schema=int(data.get("schema", _SCHEMA)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ManifestError(f"unreadable manifest: {exc}") from exc


@dataclass
class VerificationReport:
    signature_valid: bool
    tampered: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    size_mismatch: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.signature_valid and not (self.tampered or self.missing or self.size_mismatch)


def _key(key: str | bytes | None) -> bytes:
    raw = key if key is not None else os.getenv(KEY_ENV, "")
    data = raw.encode() if isinstance(raw, str) else bytes(raw)
    if len(data) < MIN_KEY_BYTES:
        raise SigningKeyMissing(f"no signing key of at least {MIN_KEY_BYTES} bytes (set {KEY_ENV}); refusing")
    return data


def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _sign(manifest: Manifest, key: bytes) -> str:
    return hmac.new(key, _canonical(manifest.payload()), hashlib.sha256).hexdigest()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _inside(base: Path, rel: str) -> Path:
    """The file `rel` names under `base`, refused if it leaves `base`.

    Checked twice: lexically (normpath + prefix, which touches no file) and then
    after symlinks are resolved, so neither `..` nor a link can escape.
    """
    root = os.path.normpath(os.path.abspath(base))
    candidate = os.path.normpath(os.path.join(root, rel))
    # A plain startswith guard on the normalised value (no compound condition),
    # so static analysis can see the check. The base itself is never a file,
    # so refusing it costs nothing.
    if not candidate.startswith(root + os.sep):
        raise ManifestError(f"path escapes the base directory: {rel!r}")
    resolved_root = os.path.realpath(root)
    resolved = os.path.realpath(candidate)
    if not resolved.startswith(resolved_root + os.sep):
        raise ManifestError(f"path escapes the base directory: {rel!r}")
    return Path(resolved)


def build_manifest(
    base_dir: str | Path,
    files: list[str],
    *,
    source: str,
    licence: str,
    created_by: str,
    key: str | bytes | None = None,
    now: datetime | None = None,
) -> Manifest:
    """Hash `files` (relative to `base_dir`) and sign the result."""
    k = _key(key)
    for name, value in (("source", source), ("licence", licence), ("created_by", created_by)):
        if not str(value).strip():
            raise ManifestError(f"{name} is required (use an explicit 'UNKNOWN' if it really is)")
    if not files:
        raise ManifestError("a manifest needs at least one file")
    base = Path(base_dir)
    entries = []
    for rel in files:
        target = _inside(base, rel)
        if not target.is_file():
            raise ManifestError(f"not a file: {rel}")
        entries.append(
            ArtifactEntry(
                path=Path(rel).as_posix(),
                sha256=_sha256(target),
                size=target.stat().st_size,
                source=source,
                licence=licence,
                created_by=created_by,
            )
        )
    manifest = Manifest(entries=entries, created_at=(now or datetime.now(UTC)).isoformat())
    manifest.signature = _sign(manifest, k)
    return manifest


def verify_manifest(manifest: Manifest, base_dir: str | Path, *, key: str | bytes | None = None) -> VerificationReport:
    """Check the signature, then every file. Reports; never repairs."""
    k = _key(key)
    report = VerificationReport(signature_valid=hmac.compare_digest(manifest.signature, _sign(manifest, k)))
    base = Path(base_dir)
    for e in manifest.entries:
        try:
            target = _inside(base, e.path)
        except ManifestError:
            report.tampered.append(e.path)
            continue
        if not target.is_file():
            report.missing.append(e.path)
            continue
        if target.stat().st_size != e.size:
            report.size_mismatch.append(e.path)
        if not hmac.compare_digest(_sha256(target), e.sha256):
            report.tampered.append(e.path)
    return report
