#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fetch manifest models at their pinned revision, verifying every hash.

DEFAULT IS A DRY RUN: it prints the plan (per-model and total bytes, free disk at
the destination) and downloads nothing. ``--execute`` is required to download
and needs an explicit ``--model`` / ``--tier`` / ``--all``. It REFUSES (exit 2)
when free space is below the bytes still needed plus a safety margin (default
2 GiB).

Destination: ``HOPEFX_MODEL_DIR`` or ``<repo>/.cache/hopefx-models`` (gitignored;
weights are never committed). Layout ``<dest>/<org>/<name>/<revision>/<path>``.
Downloads use stdlib HTTPS (HTTPS_PROXY and the CA bundle env are honoured by
urllib), resume through ``.part`` files and Range requests, and fetch from
``/resolve/<pinned sha>/<path>``. Every file is verified (sha256 for LFS files,
git blob sha1 for the rest); a file that fails is deleted and reported, and
``.verified.json`` is written for a model only when every file passed. No token
is read, sent or stored.

Exit codes: 0 ok / dry run, 1 usage or manifest error, 2 insufficient space,
3 download or verification failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
DEFAULT_MARGIN_BYTES = 2 * 1024**3
TIERS = ("S", "M", "L", "XL")
RESOLVE_URL = "https://huggingface.co/{repo}/resolve/{rev}/{path}"
_REV = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
CHUNK = 1024 * 1024

Opener = Callable[[str, dict[str, str]], Any]
DiskFree = Callable[[Path], int]


class ManifestError(Exception):
    pass


class InsufficientSpace(Exception):
    pass


class VerificationFailed(Exception):
    pass


def default_dest() -> Path:
    env = os.environ.get("HOPEFX_MODEL_DIR")
    return Path(env) if env else REPO_ROOT / ".cache" / "hopefx-models"


def free_bytes(path: Path) -> int:
    """Free bytes on the filesystem that holds (or would hold) ``path``."""
    p = path.resolve() if path.exists() else path.absolute()
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def urllib_opener(url: str, headers: dict[str, str]) -> Any:
    """HTTPS GET with the given headers only (never credentials)."""
    if not url.startswith("https://"):
        raise ValueError(f"refusing non-https URL: {url}")
    req = urllib.request.Request(url, headers=dict(headers))
    return urllib.request.urlopen(req, timeout=60)  # nosec B310


def _safe_rel(path: object) -> bool:
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path or "\x00" in path:
        return False
    return all(part not in ("", ".", "..") for part in path.split("/"))


def load_manifest(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestError(f"cannot read manifest {path}: {exc}") from exc
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list) or not models:
        raise ManifestError("manifest has no models")
    for rec in models:
        rid = rec.get("id")
        if not isinstance(rid, str) or not _REPO.match(rid) or any(s.strip(".") == "" for s in rid.split("/")):
            raise ManifestError(f"bad model id {rid!r}")
        if rec.get("tier") not in TIERS:
            raise ManifestError(f"{rid}: unknown tier {rec.get('tier')!r}")
        if not _REV.match(str(rec.get("revision", ""))):
            raise ManifestError(f"{rid}: revision is not a 40-char commit sha")
        files = rec.get("files")
        if not isinstance(files, list) or not files:
            raise ManifestError(f"{rid}: no files")
        for f in files:
            if not _safe_rel(f.get("path")):
                raise ManifestError(f"{rid}: unsafe path {f.get('path')!r}")
            if not isinstance(f.get("size"), int) or f["size"] < 0:
                raise ManifestError(f"{rid}: bad size for {f.get('path')!r}")
            has_sha, has_blob = "sha256" in f, "git_blob_id" in f
            if has_sha == has_blob:
                raise ManifestError(f"{rid}: {f.get('path')!r} needs exactly one of sha256 / git_blob_id")
            if has_sha and not _SHA256.match(str(f["sha256"])):
                raise ManifestError(f"{rid}: bad sha256 for {f['path']!r}")
            if has_blob and not _REV.match(str(f["git_blob_id"])):
                raise ManifestError(f"{rid}: bad git_blob_id for {f['path']!r}")
    return data


def select(manifest: dict[str, Any], models: Sequence[str], tiers: Sequence[str]) -> list[dict[str, Any]]:
    recs = manifest["models"]
    known = {r["id"] for r in recs}
    for m in models:
        if m not in known:
            raise ManifestError(f"unknown model {m!r}")
    for t in tiers:
        if t not in TIERS:
            raise ManifestError(f"unknown tier {t!r}")
    if not models and not tiers:
        return list(recs)
    return [r for r in recs if r["id"] in models or r["tier"] in tiers]


def model_root(dest: Path, rec: dict[str, Any]) -> Path:
    org, name = rec["id"].split("/")
    return dest / org / name / rec["revision"]


def file_hash_ok(path: Path, f: dict[str, Any]) -> bool:
    if "sha256" in f:
        h = hashlib.sha256()
        expect = f["sha256"]
    else:
        h = hashlib.sha1(b"blob %d\0" % f["size"], usedforsecurity=False)  # git blob id
        expect = f["git_blob_id"]
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest() == expect


def remaining_bytes(root: Path, rec: dict[str, Any]) -> int:
    if (root / ".verified.json").exists():
        return 0
    need = 0
    for f in rec["files"]:
        final = root / f["path"]
        part = final.with_name(final.name + ".part")
        if final.exists() and final.stat().st_size == f["size"]:
            continue
        have = part.stat().st_size if part.exists() and part.stat().st_size <= f["size"] else 0
        need += f["size"] - have
    return need


def _gib(n: int) -> str:
    return f"{n / 1024**3:.2f} GiB"


def plan(recs: Sequence[dict[str, Any]], dest: Path) -> tuple[int, int]:
    total = need = 0
    for rec in recs:
        rem = remaining_bytes(model_root(dest, rec), rec)
        total += rec["total_bytes"]
        need += rem
        print(
            f"  {rec['id']:<34} tier={rec['tier']:<2} {rec['role']:<9} rev={rec['revision'][:12]} "
            f"files={len(rec['files']):<4} bytes={rec['total_bytes']} ({_gib(rec['total_bytes'])}) "
            f"remaining={rem} licence={rec['licence']}"
        )
    return total, need


def _download_file(
    root: Path, rec: dict[str, Any], f: dict[str, Any], opener: Opener, free: DiskFree, margin: int
) -> None:
    final = root / f["path"]
    part = final.with_name(final.name + ".part")
    final.parent.mkdir(parents=True, exist_ok=True)
    size = f["size"]
    if final.exists():
        if final.stat().st_size == size and file_hash_ok(final, f):
            return
        final.unlink()  # present but wrong: redownload
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    if free(final.parent) < (size - have) + margin:
        raise InsufficientSpace(
            f"insufficient free space for {rec['id']}/{f['path']} (needs {size - have} bytes + margin)"
        )
    if have < size:
        url = RESOLVE_URL.format(repo=rec["id"], rev=rec["revision"], path=f["path"])
        headers = {"Range": f"bytes={have}-"} if have else {}
        resp = opener(url, headers)
        try:
            status = getattr(resp, "status", 200)
            if status not in (200, 206):
                raise OSError(f"HTTP {status} for {f['path']}")
            if have and status == 200:
                have = 0  # server ignored Range: restart
            with part.open("ab" if have else "wb") as out:
                while True:
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
        finally:
            resp.close()
    got = part.stat().st_size if part.exists() else 0
    if got != size:
        if got > size:
            part.unlink()
        raise OSError(f"{f['path']}: size {got} != expected {size}")
    part.replace(final)
    if not file_hash_ok(final, f):
        final.unlink()
        raise VerificationFailed(f"{f['path']}: hash mismatch; file deleted")


def fetch_model(dest: Path, rec: dict[str, Any], opener: Opener, free: DiskFree, margin: int) -> bool:
    root = model_root(dest, rec)
    if (root / ".verified.json").exists():
        print(f"ok   {rec['id']} already verified")
        return True
    failures = 0
    for f in rec["files"]:
        try:
            _download_file(root, rec, f, opener, free, margin)
        except InsufficientSpace:
            raise
        except (VerificationFailed, OSError) as exc:
            failures += 1
            print(f"FAIL {rec['id']}: {exc}", file=sys.stderr)
    if failures:
        return False
    marker = {
        "id": rec["id"],
        "revision": rec["revision"],
        "files": [
            {
                "path": f["path"],
                "size": f["size"],
                **({"sha256": f["sha256"]} if "sha256" in f else {"git_blob_id": f["git_blob_id"]}),
            }
            for f in rec["files"]
        ],
    }
    (root / ".verified.json").write_text(json.dumps(marker, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    print(f"ok   {rec['id']} verified ({len(rec['files'])} files)")
    return True


def main(argv: Sequence[str] | None = None, *, opener: Opener = urllib_opener, disk_free: DiskFree = free_bytes) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--dest", type=Path, default=None)
    ap.add_argument("--model", action="append", default=[], help="repo id (repeatable)")
    ap.add_argument("--tier", action="append", default=[], help="S|M|L|XL (repeatable)")
    ap.add_argument(
        "--all", action="store_true", help="select every model (needed with --execute and no --model/--tier)"
    )
    ap.add_argument("--execute", action="store_true", help="actually download (default is a dry run)")
    ap.add_argument(
        "--margin-bytes", type=int, default=DEFAULT_MARGIN_BYTES, help="free-space safety margin (default 2 GiB)"
    )
    args = ap.parse_args(argv)
    dest = args.dest or default_dest()
    try:
        manifest = load_manifest(args.manifest)
        recs = select(manifest, args.model, args.tier)
    except ManifestError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.execute and not (args.model or args.tier or args.all):
        print("ERROR: --execute needs --model, --tier or --all", file=sys.stderr)
        return 1
    print(
        ("EXECUTE" if args.execute else "DRY RUN (nothing is downloaded; pass --execute to download)") + f" -> {dest}"
    )
    total, need = plan(recs, dest)
    free = disk_free(dest)
    print(
        f"total bytes: {total} ({_gib(total)}); still needed: {need} ({_gib(need)}); safety margin: {args.margin_bytes}"
    )
    print(
        f"free disk at destination: {free} ({_gib(free)}); {'fits' if free >= need + args.margin_bytes else 'DOES NOT FIT'}"
    )
    if not args.execute:
        return 0
    if free < need + args.margin_bytes:
        print(
            f"REFUSED: insufficient free space: need {need} + margin {args.margin_bytes}, have {free}", file=sys.stderr
        )
        return 2
    ok = True
    try:
        for rec in recs:
            ok = fetch_model(dest, rec, opener, disk_free, args.margin_bytes) and ok
    except InsufficientSpace as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    return 0 if ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
