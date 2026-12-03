#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build the pinned, licence-checked model manifest (metadata only, never weights).

Queries the public Hugging Face model API (``?blobs=true``) for a fixed list of
repositories and writes ``ml/model_manifest/manifest.json``: per repository the
full 40-char commit sha, licence, and per file its size and a hash.

* LFS files carry ``sha256`` (from ``lfs.sha256``).
* Non-LFS files carry ``git_blob_id`` - the git blob sha1 - under that name; it
  is never labelled sha256.

The builder REFUSES a repository whose licence is not in ``LICENCE_ALLOWLIST``,
that is gated or private, or whose response lacks a commit sha, a file size or a
safe path. Output is deterministic (sorted keys, sorted models and files) so a
re-run is byte-identical unless upstream changed; ``--check`` re-queries and
reports drift without writing. Standard library only. Sends no credentials.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
SCHEMA_VERSION = 1
API_URL = "https://huggingface.co/api/models/{repo}?blobs=true"
# Inclusion AND distillation allowlist: only these licences enter the manifest,
# and distillation_eligible is derived from nothing else.
LICENCE_ALLOWLIST = frozenset({"apache-2.0", "mit"})
TIERS = ("S", "M", "L", "XL")
ROLES = ("primary", "reference")
_SHA1 = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

DEFAULT_SPECS: tuple[tuple[str, str, str], ...] = (
    ("Qwen/Qwen3-4B", "S", "primary"),
    ("Qwen/Qwen3-8B", "M", "primary"),
    ("Qwen/Qwen3-32B", "L", "primary"),
    ("Qwen/Qwen3-30B-A3B", "L", "primary"),
    ("Qwen/Qwen3-235B-A22B", "XL", "primary"),
    ("allenai/OLMo-2-1124-7B", "M", "reference"),
    ("microsoft/Phi-4-mini-instruct", "S", "reference"),
    ("mistralai/Mistral-7B-v0.3", "M", "reference"),
)

Fetcher = Callable[[str], dict[str, Any]]


class ManifestRefused(Exception):
    """A repository may not enter the manifest."""


def safe_path(path: object) -> bool:
    """A relative, forward-slash path with no traversal."""
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path or "\x00" in path:
        return False
    return all(part not in ("", ".", "..") for part in path.split("/"))


def _file_record(repo_id: str, sib: dict[str, Any]) -> dict[str, Any]:
    path = sib.get("rfilename")
    if not safe_path(path):
        raise ManifestRefused(f"{repo_id}: unsafe file path {path!r}")
    size = sib.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ManifestRefused(f"{repo_id}: file {path!r} has no size")
    lfs = sib.get("lfs")
    if lfs:
        digest = lfs.get("sha256") if isinstance(lfs, dict) else None
        if not isinstance(digest, str) or not _SHA256.match(digest):
            raise ManifestRefused(f"{repo_id}: LFS file {path!r} has no sha256")
        return {"path": path, "size": size, "sha256": digest}
    blob = sib.get("blobId")
    if not isinstance(blob, str) or not _SHA1.match(blob):
        raise ManifestRefused(f"{repo_id}: file {path!r} has no git blob id")
    return {"path": path, "size": size, "git_blob_id": blob}


def build_record(repo_id: str, tier: str, role: str, api: dict[str, Any]) -> dict[str, Any]:
    if tier not in TIERS:
        raise ManifestRefused(f"{repo_id}: unknown tier {tier!r}")
    if role not in ROLES:
        raise ManifestRefused(f"{repo_id}: unknown role {role!r}")
    if api.get("private"):
        raise ManifestRefused(f"{repo_id}: private repository")
    if api.get("gated"):
        raise ManifestRefused(f"{repo_id}: gated repository ({api.get('gated')!r})")
    sha = api.get("sha")
    if not isinstance(sha, str) or not _SHA1.match(sha):
        raise ManifestRefused(f"{repo_id}: API response lacks a 40-char revision sha")
    licence = (api.get("cardData") or {}).get("license")
    licence = licence.strip().lower() if isinstance(licence, str) else ""
    if licence not in LICENCE_ALLOWLIST:
        raise ManifestRefused(
            f"{repo_id}: licence {licence or 'missing'!r} is not in the allowlist {sorted(LICENCE_ALLOWLIST)}"
        )
    siblings = api.get("siblings") or []
    if not siblings:
        raise ManifestRefused(f"{repo_id}: no files listed")
    files = sorted((_file_record(repo_id, s) for s in siblings), key=lambda f: f["path"])
    return {
        "id": repo_id,
        "tier": tier,
        "role": role,
        "revision": sha,
        "licence": licence,
        "gated": False,
        "files": files,
        "total_bytes": sum(f["size"] for f in files),
        # Purpose flags: off by default; change only through ai/knowledge flag-change.
        "can_train": False,
        "can_retrieve": False,
        "distillation_eligible": licence in LICENCE_ALLOWLIST,
    }


def build_manifest(specs: Sequence[tuple[str, str, str]], fetcher: Fetcher) -> dict[str, Any]:
    models = [build_record(repo, tier, role, fetcher(repo)) for repo, tier, role in specs]
    models.sort(key=lambda r: r["id"])
    return {"schema_version": SCHEMA_VERSION, "source": "huggingface.co", "models": models}


def render(manifest: dict[str, Any]) -> str:
    return json.dumps(manifest, sort_keys=True, indent=1) + "\n"


def http_fetcher(opener: Callable[..., Any] | None = None, timeout: float = 60.0) -> Fetcher:
    """Metadata-only GET; no credentials are ever attached (HTTPS_PROXY / CA env honoured)."""
    open_ = opener or urllib.request.urlopen

    def fetch(repo_id: str) -> dict[str, Any]:
        req = urllib.request.Request(API_URL.format(repo=repo_id), headers={"User-Agent": "model-manifest-builder"})
        with open_(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    return fetch


def main(
    argv: Sequence[str] | None = None,
    *,
    fetcher: Fetcher | None = None,
    specs: Sequence[tuple[str, str, str]] = DEFAULT_SPECS,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="re-query and report drift; write nothing")
    args = ap.parse_args(argv)
    try:
        text = render(build_manifest(specs, fetcher or http_fetcher()))
    except ManifestRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"ERROR: could not query the model API: {exc}", file=sys.stderr)
        return 3
    if args.check:
        if not args.out.exists():
            print(f"drift: {args.out} does not exist")
            return 1
        if args.out.read_text(encoding="utf-8") == text:
            print("no drift")
            return 0
        print("drift: upstream metadata differs from the committed manifest")
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
