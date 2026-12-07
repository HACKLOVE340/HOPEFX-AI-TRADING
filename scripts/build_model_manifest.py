#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build the pinned, licence-checked model and dataset manifest (metadata only, never weights).

Queries the public Hugging Face model API (``?blobs=true``) for a fixed list of
repositories and writes ``ml/model_manifest/manifest.json``: per repository the
full 40-char commit sha, licence, and per file its size and a hash.

* LFS files carry ``sha256`` (from ``lfs.sha256``).
* Non-LFS files carry ``git_blob_id`` - the git blob sha1 - under that name; it
  is never labelled sha256.

The builder REFUSES a repository whose licence is not in ``LICENCE_ALLOWLIST``,
that is gated or private, or whose response lacks a commit sha, a file size or a
safe path. Datasets get the same treatment under their own allowlist
(``DATASET_LICENCE_ALLOWLIST``) and are REFUSED when gated, unlicensed, unpinned,
excluded (CANDOR, Dukascopy, trading/user data) or in ``KNOWN_UNRESOLVED``.

Licence evidence (OWNER_DIRECTIVES 63 item 3): a Hub tag is not a licence. For each
model the builder also fetches the repository's top-level ``LICENSE`` /
``LICENSE.md`` / ``LICENSE.txt`` (small, capped, checked against the pinned hash)
and records its sha256 and byte length. ``distillation_eligible`` is true only when
the tag is allowlisted AND that file was read; otherwise it is false with a recorded
``distillation_block_reason``. Dataset licence text is NOT read here
(``licence_text_read: false``). Every record carries ``download_approved: false``.
Output is deterministic (sorted keys, sorted models and files) so a
re-run is byte-identical unless upstream changed; ``--check`` re-queries and
reports drift without writing. Standard library only. Sends no credentials.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
SCHEMA_VERSION = 2
API_URL = "https://huggingface.co/api/models/{repo}?blobs=true"
DATASET_API_URL = "https://huggingface.co/api/datasets/{repo}?blobs=true"
LICENCE_FILE_URL = "https://huggingface.co/{repo}/resolve/{rev}/{name}"
LICENCE_FILE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt")
MAX_LICENCE_BYTES = 256 * 1024
# Inclusion AND distillation allowlist: only these licences enter the manifest,
# and distillation_eligible is derived from nothing else.
LICENCE_ALLOWLIST = frozenset({"apache-2.0", "mit"})
# Datasets: apache-2.0, mit, cc-by-4.0, cc-by-sa-4.0, cc0-1.0 and any bsd-* tag.
DATASET_LICENCE_ALLOWLIST = frozenset({"apache-2.0", "mit", "cc-by-4.0", "cc-by-sa-4.0", "cc0-1.0"})
PURPOSES = ("eval", "safety", "preference")
# Never enter the manifest, whatever their licence tag says (CANDOR; Dukascopy;
# trading or user data). Matched case-insensitively against the whole repo id.
EXCLUDED_ID_PATTERNS = (
    re.compile(r"candor", re.IGNORECASE),
    re.compile(r"dukascopy", re.IGNORECASE),
    re.compile(r"trading", re.IGNORECASE),
    re.compile(r"user[-_ ]?data", re.IGNORECASE),
)
# Referenced earlier but the Hub returned no licence data: not included until resolved.
KNOWN_UNRESOLVED: dict[str, str] = {
    "NousResearch/hermes-function-calling-v1": "Hub API returned no licence data on 2026-12-03",
    "HuggingFaceH4/mt_bench_prompts": "Hub API returned no licence data on 2026-12-03",
}
TIERS = ("S", "M", "L", "XL")
ROLES = ("primary", "reference", "quantised_runtime")
_SHA1 = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

DEFAULT_SPECS: tuple[tuple[str, str, str], ...] = (
    ("Qwen/Qwen3-4B", "S", "primary"),
    ("Qwen/Qwen3-8B", "M", "primary"),
    ("Qwen/Qwen3-4B-GGUF", "S", "quantised_runtime"),
    ("Qwen/Qwen3-8B-GGUF", "M", "quantised_runtime"),
    ("Qwen/Qwen3-32B", "L", "primary"),
    ("Qwen/Qwen3-30B-A3B", "L", "primary"),
    ("Qwen/Qwen3-235B-A22B", "XL", "primary"),
    ("allenai/OLMo-2-1124-7B", "M", "reference"),
    ("microsoft/Phi-4-mini-instruct", "S", "reference"),
    ("mistralai/Mistral-7B-v0.3", "M", "reference"),
)

DEFAULT_DATASET_SPECS: tuple[tuple[str, str], ...] = (
    ("nvidia/Aegis-AI-Content-Safety-Dataset-2.0", "safety"),
    ("nvidia/HelpSteer3", "preference"),
    ("TIGER-Lab/MMLU-Pro", "eval"),
    ("openai/gsm8k", "eval"),
    ("truthfulqa/truthful_qa", "eval"),
    ("JailbreakBench/JBB-Behaviors", "safety"),
    ("deepset/prompt-injections", "safety"),
    ("zeroshot/twitter-financial-news-sentiment", "eval"),
)

Fetcher = Callable[[str], dict[str, Any]]
FileFetcher = Callable[[str, str, str], bytes]


class ManifestRefused(Exception):
    """A repository may not enter the manifest."""


def is_excluded(repo_id: str) -> bool:
    return any(p.search(repo_id) for p in EXCLUDED_ID_PATTERNS)


def _licence_allowed(licence: str) -> bool:
    return licence in DATASET_LICENCE_ALLOWLIST or (licence.startswith("bsd-") and len(licence) > 4)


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


def find_licence_file(api: dict[str, Any]) -> str | None:
    """Name of a top-level LICENSE / LICENSE.md / LICENSE.txt sibling, else None."""
    names = {sib.get("rfilename") for sib in api.get("siblings") or []}
    for name in LICENCE_FILE_NAMES:
        if name in names:
            return name
    return None


def _check_licence_bytes(repo_id: str, sib: dict[str, Any], text: bytes) -> None:
    lfs = sib.get("lfs")
    if lfs:
        ok = hashlib.sha256(text).hexdigest() == (lfs.get("sha256") if isinstance(lfs, dict) else None)
    else:
        git = hashlib.sha1(b"blob %d\0" % len(text) + text, usedforsecurity=False).hexdigest()  # git blob id
        ok = git == sib.get("blobId")
    if not ok:
        raise ManifestRefused(f"{repo_id}: fetched licence file does not match the pinned hash")


def _licence_evidence(repo_id: str, api: dict[str, Any], text: bytes | None) -> dict[str, Any]:
    name = find_licence_file(api)
    blank: dict[str, Any] = {
        "licence_file_name": name,
        "licence_file_read": False,
        "licence_file_sha256": None,
        "licence_file_bytes": None,
    }
    if name is None:
        return {**blank, "block": "no_licence_file"}
    sib = next(s for s in api["siblings"] if s.get("rfilename") == name)
    if not isinstance(sib.get("size"), int) or sib["size"] > MAX_LICENCE_BYTES:
        return {**blank, "block": "licence_file_too_large"}
    if text is None:
        return {**blank, "block": "licence_file_not_fetched"}
    if len(text) > MAX_LICENCE_BYTES or len(text) != sib["size"]:
        raise ManifestRefused(f"{repo_id}: fetched licence file does not match the pinned size")
    _check_licence_bytes(repo_id, sib, text)
    return {
        **blank,
        "licence_file_read": True,
        "licence_file_sha256": hashlib.sha256(text).hexdigest(),
        "licence_file_bytes": len(text),
        "block": None,
    }


def _refuse_excluded(repo_id: str) -> None:
    if is_excluded(repo_id):
        raise ManifestRefused(f"{repo_id}: excluded (CANDOR, Dukascopy or trading/user data are never added)")


def build_record(
    repo_id: str, tier: str, role: str, api: dict[str, Any], licence_text: bytes | None = None
) -> dict[str, Any]:
    _refuse_excluded(repo_id)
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
    ev = _licence_evidence(repo_id, api, licence_text)
    block = ev.pop("block")
    return {
        "id": repo_id,
        "tier": tier,
        "role": role,
        "revision": sha,
        "licence": licence,
        "gated": False,
        "files": files,
        "total_bytes": sum(f["size"] for f in files),
        **ev,
        # Purpose flags: off by default; change only through ai/knowledge flag-change.
        "can_train": False,
        "can_retrieve": False,
        # Eligible only when the allowlisted tag is backed by a LICENSE file we actually read.
        "distillation_eligible": ev["licence_file_read"],
        "distillation_block_reason": block,
        "download_approved": False,
    }


def _dataset_licence(ds_id: str, api: dict[str, Any]) -> str:
    raw = (api.get("cardData") or {}).get("license")
    if isinstance(raw, list):
        if len(raw) != 1:
            raise ManifestRefused(f"{ds_id}: licence tag must be exactly one value, got {raw!r}")
        raw = raw[0]
    licence = raw.strip().lower() if isinstance(raw, str) else ""
    if not licence:
        raise ManifestRefused(f"{ds_id}: dataset has no licence tag")
    if not _licence_allowed(licence):
        raise ManifestRefused(
            f"{ds_id}: licence {licence!r} is not in the dataset allowlist {sorted(DATASET_LICENCE_ALLOWLIST)} or bsd-*"
        )
    return licence


def build_dataset_record(ds_id: str, purpose: str, api: dict[str, Any]) -> dict[str, Any]:
    _refuse_excluded(ds_id)
    if ds_id in KNOWN_UNRESOLVED:
        raise ManifestRefused(f"{ds_id}: unresolved licence ({KNOWN_UNRESOLVED[ds_id]})")
    if purpose not in PURPOSES:
        raise ManifestRefused(f"{ds_id}: unknown purpose {purpose!r}")
    if api.get("private"):
        raise ManifestRefused(f"{ds_id}: private dataset")
    if api.get("gated"):
        raise ManifestRefused(f"{ds_id}: gated dataset ({api.get('gated')!r})")
    sha = api.get("sha")
    if not isinstance(sha, str) or not _SHA1.match(sha):
        raise ManifestRefused(f"{ds_id}: API response lacks a 40-char revision sha")
    licence = _dataset_licence(ds_id, api)
    siblings = api.get("siblings") or []
    if not siblings:
        raise ManifestRefused(f"{ds_id}: no files listed")
    files = sorted((_file_record(ds_id, s) for s in siblings), key=lambda f: f["path"])
    return {
        "id": ds_id,
        "purpose": purpose,
        "revision": sha,
        "licence": licence,
        "gated": False,
        "files": files,
        "total_bytes": sum(f["size"] for f in files),
        "can_train": False,
        "can_retrieve": False,
        "licence_text_read": False,
        "download_approved": False,
    }


def build_manifest(
    specs: Sequence[tuple[str, str, str]],
    fetcher: Fetcher,
    file_fetcher: FileFetcher | None = None,
    dataset_specs: Sequence[tuple[str, str]] = (),
    dataset_fetcher: Fetcher | None = None,
) -> dict[str, Any]:
    models = []
    for repo, tier, role in specs:
        api = fetcher(repo)
        name = find_licence_file(api)
        text = None
        if file_fetcher is not None and name is not None and isinstance(api.get("sha"), str):
            sib = next(s for s in api["siblings"] if s.get("rfilename") == name)
            if isinstance(sib.get("size"), int) and sib["size"] <= MAX_LICENCE_BYTES:
                text = file_fetcher(repo, api["sha"], name)
        models.append(build_record(repo, tier, role, api, licence_text=text))
    models.sort(key=lambda r: r["id"])
    if dataset_specs and dataset_fetcher is None:
        raise ManifestRefused("dataset specs given without a dataset fetcher")
    datasets = [build_dataset_record(ds, purpose, dataset_fetcher(ds)) for ds, purpose in dataset_specs]  # type: ignore[misc]
    datasets.sort(key=lambda r: r["id"])
    return {"schema_version": SCHEMA_VERSION, "source": "huggingface.co", "models": models, "datasets": datasets}


def render(manifest: dict[str, Any]) -> str:
    return json.dumps(manifest, sort_keys=True, indent=1) + "\n"


def _json_fetcher(url_template: str, opener: Callable[..., Any] | None, timeout: float) -> Fetcher:
    open_ = opener or urllib.request.urlopen

    def fetch(repo_id: str) -> dict[str, Any]:
        req = urllib.request.Request(
            url_template.format(repo=repo_id), headers={"User-Agent": "model-manifest-builder"}
        )
        with open_(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    return fetch


def http_fetcher(opener: Callable[..., Any] | None = None, timeout: float = 60.0) -> Fetcher:
    """Metadata-only GET; no credentials are ever attached (HTTPS_PROXY / CA env honoured)."""
    return _json_fetcher(API_URL, opener, timeout)


def dataset_http_fetcher(opener: Callable[..., Any] | None = None, timeout: float = 60.0) -> Fetcher:
    """Metadata-only GET of a dataset's API record; no credentials."""
    return _json_fetcher(DATASET_API_URL, opener, timeout)


def licence_file_fetcher(opener: Callable[..., Any] | None = None, timeout: float = 60.0) -> FileFetcher:
    """GET one small LICENSE file at a pinned revision, capped at MAX_LICENCE_BYTES; no credentials."""
    open_ = opener or urllib.request.urlopen

    def fetch(repo_id: str, revision: str, name: str) -> bytes:
        url = LICENCE_FILE_URL.format(repo=repo_id, rev=revision, name=name)
        req = urllib.request.Request(url, headers={"User-Agent": "model-manifest-builder"})
        with open_(req, timeout=timeout) as resp:
            data = resp.read(MAX_LICENCE_BYTES + 1)
        if len(data) > MAX_LICENCE_BYTES:
            raise ManifestRefused(f"{repo_id}: licence file {name} exceeds {MAX_LICENCE_BYTES} bytes")
        return data

    return fetch


def main(
    argv: Sequence[str] | None = None,
    *,
    fetcher: Fetcher | None = None,
    file_fetcher: FileFetcher | None = None,
    dataset_fetcher: Fetcher | None = None,
    specs: Sequence[tuple[str, str, str]] = DEFAULT_SPECS,
    dataset_specs: Sequence[tuple[str, str]] | None = None,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="re-query and report drift; write nothing")
    args = ap.parse_args(argv)
    try:
        live = fetcher is None  # real network only when nothing was injected
        if live:
            fetcher, file_fetcher, dataset_fetcher = http_fetcher(), licence_file_fetcher(), dataset_http_fetcher()
        if dataset_specs is None:
            dataset_specs = DEFAULT_DATASET_SPECS if dataset_fetcher is not None else ()
        text = render(build_manifest(specs, fetcher, file_fetcher, dataset_specs, dataset_fetcher))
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
