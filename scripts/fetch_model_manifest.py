#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fetch manifest models and datasets at their pinned revision, verifying every hash.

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

Approval gate: a record whose ``download_approved`` is not exactly true (a missing
key counts as false) is REFUSED by ``--execute`` (exit 4) unless the operator passes
BOTH ``--i-have-read-the-licence`` and ``--approved-run <id>``; both are recorded in
that record's ``.verified.json`` under ``approval``. The dry run prints each record's
flag state. Datasets are selected with ``--dataset <id>`` (or ``--all-datasets``) and
land under ``<dest>/datasets/<org>/<name>/<revision>/``; nothing is ever fetched
because a dataset or model is merely listed.

File selection: ``--include <glob>`` (repeatable) and ``--exclude <glob>`` (repeatable)
narrow each SELECTED repository to the matching files, applied after the repositories
are chosen. A pattern with no ``/`` also matches a file's base name. The plan, the
free-space check and the download all use the selected files only. A repository whose
selection matches no file is REFUSED (exit 1) before anything is requested. For a
partial selection ``.verified.json`` lists only the files that were verified and carries
a ``selection`` block saying so (``partial``, ``scope``, ``unverified_files``): such a
marker certifies those files, not the whole repository.

Exit codes: 0 ok / dry run, 1 usage or manifest error (including a selection that
matches no file), 2 insufficient space, 3 download or verification failure,
4 approval refused.
"""

from __future__ import annotations

import argparse
import fnmatch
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
DATASET_RESOLVE_URL = "https://huggingface.co/datasets/{repo}/resolve/{rev}/{path}"
_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
EXIT_APPROVAL_REFUSED = 4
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


def _validate_record(rec: Any, *, dataset: bool) -> None:
    rid = rec.get("id") if isinstance(rec, dict) else None
    if not isinstance(rid, str) or not _REPO.match(rid) or any(s.strip(".") == "" for s in rid.split("/")):
        raise ManifestError(f"bad {'dataset' if dataset else 'model'} id {rid!r}")
    if not dataset and rec.get("tier") not in TIERS:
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


def is_dataset(rec: dict[str, Any]) -> bool:
    return "purpose" in rec


def load_manifest(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestError(f"cannot read manifest {path}: {exc}") from exc
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list) or not models:
        raise ManifestError("manifest has no models")
    datasets = data.get("datasets", [])
    if not isinstance(datasets, list):
        raise ManifestError("manifest datasets is not a list")
    for rec in models:
        _validate_record(rec, dataset=False)
    for rec in datasets:
        _validate_record(rec, dataset=True)
        if not is_dataset(rec):
            raise ManifestError(f"{rec['id']}: dataset record has no purpose")
    return data


def select(
    manifest: dict[str, Any],
    models: Sequence[str],
    tiers: Sequence[str],
    datasets: Sequence[str] = (),
    all_datasets: bool = False,
) -> list[dict[str, Any]]:
    recs = manifest["models"]
    ds_recs = manifest.get("datasets", [])
    known = {r["id"] for r in recs}
    for m in models:
        if m not in known:
            raise ManifestError(f"unknown model {m!r}")
    known_ds = {r["id"] for r in ds_recs}
    for d in datasets:
        if d not in known_ds:
            raise ManifestError(f"unknown dataset {d!r}")
    for t in tiers:
        if t not in TIERS:
            raise ManifestError(f"unknown tier {t!r}")
    if not models and not tiers and not datasets and not all_datasets:
        return list(recs) + list(ds_recs)
    chosen = [r for r in recs if r["id"] in models or r["tier"] in tiers]
    chosen += [r for r in ds_recs if all_datasets or r["id"] in datasets]
    return chosen


def _matches(path: str, pattern: str) -> bool:
    if fnmatch.fnmatchcase(path, pattern):
        return True
    return "/" not in pattern and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)


def apply_file_selection(
    recs: Sequence[dict[str, Any]], includes: Sequence[str], excludes: Sequence[str]
) -> list[dict[str, Any]]:
    """Narrow each record to the files matching ``includes`` (all when empty) minus ``excludes``.

    Returns copies with ``files`` and ``total_bytes`` recomputed and, when a pattern was
    given, an internal ``_selection`` block. Raises ``ManifestError`` for a record
    whose selection is empty. With no patterns the records are returned unchanged.
    """
    if not includes and not excludes:
        return list(recs)
    out: list[dict[str, Any]] = []
    for rec in recs:
        chosen = [
            fl
            for fl in rec["files"]
            if (not includes or any(_matches(fl["path"], p) for p in includes))
            and not any(_matches(fl["path"], p) for p in excludes)
        ]
        if not chosen:
            raise ManifestError(
                f"{rec['id']}: selection matches no file (include={list(includes)} exclude={list(excludes)})"
            )
        narrowed = dict(rec)
        narrowed["files"] = chosen
        narrowed["total_bytes"] = sum(fl["size"] for fl in chosen)
        narrowed["_selection"] = {
            "include": list(includes),
            "exclude": list(excludes),
            "manifest_paths": [fl["path"] for fl in rec["files"]],
        }
        out.append(narrowed)
    return out


def _read_marker(root: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((root / ".verified.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _file_key(fl: dict[str, Any]) -> tuple[str, int, str]:
    return (fl["path"], fl["size"], fl["sha256"] if "sha256" in fl else fl["git_blob_id"])


def _marker_covers(root: Path, rec: dict[str, Any]) -> bool:
    """True when ``.verified.json`` already verified every file selected in ``rec``."""
    marker = _read_marker(root)
    if marker is None:
        return False
    have = {_file_key(m) for m in marker.get("files", ()) if isinstance(m, dict) and "path" in m and "size" in m}
    try:
        return all(_file_key(fl) in have for fl in rec["files"])
    except KeyError:
        return False


def model_root(dest: Path, rec: dict[str, Any]) -> Path:
    org, name = rec["id"].split("/")
    base = dest / "datasets" if is_dataset(rec) else dest
    return base / org / name / rec["revision"]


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
    if _marker_covers(root, rec):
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


def _is_approved(rec: dict[str, Any]) -> bool:
    return rec.get("download_approved") is True  # missing or anything else means not approved


def _approved(rec: dict[str, Any]) -> str:
    return "true" if _is_approved(rec) else "false"


def _gib(n: int) -> str:
    return f"{n / 1024**3:.2f} GiB"


def plan(recs: Sequence[dict[str, Any]], dest: Path) -> tuple[int, int]:
    total = need = 0
    for rec in recs:
        rem = remaining_bytes(model_root(dest, rec), rec)
        total += rec["total_bytes"]
        need += rem
        kind = f"dataset {rec['purpose']:<10}" if is_dataset(rec) else f"tier={rec['tier']:<2} {rec['role']:<9}"
        print(
            f"  {rec['id']:<34} {kind} rev={rec['revision'][:12]} "
            f"files={len(rec['files']):<4} bytes={rec['total_bytes']} ({_gib(rec['total_bytes'])}) "
            f"remaining={rem} licence={rec['licence']} download_approved={_approved(rec)}"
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
        template = DATASET_RESOLVE_URL if is_dataset(rec) else RESOLVE_URL
        url = template.format(repo=rec["id"], rev=rec["revision"], path=f["path"])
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


def fetch_model(
    dest: Path,
    rec: dict[str, Any],
    opener: Opener,
    free: DiskFree,
    margin: int,
    approval: dict[str, Any] | None = None,
) -> bool:
    root = model_root(dest, rec)
    if _marker_covers(root, rec):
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
    verified = {_file_key(fl): fl for fl in rec["files"]}
    sel = rec.get("_selection")
    if sel is not None:  # keep what an earlier run already verified for this same revision
        for m in (_read_marker(root) or {}).get("files", ()):
            if isinstance(m, dict) and "path" in m and "size" in m and ("sha256" in m) != ("git_blob_id" in m):
                verified.setdefault(_file_key(m), m)
    entries = sorted(
        (
            {
                "path": fl["path"],
                "size": fl["size"],
                **({"sha256": fl["sha256"]} if "sha256" in fl else {"git_blob_id": fl["git_blob_id"]}),
            }
            for fl in verified.values()
        ),
        key=lambda e: e["path"],
    )
    marker: dict[str, Any] = {
        "id": rec["id"],
        "revision": rec["revision"],
        "files": entries,
        "approval": approval
        or {"download_approved": _is_approved(rec), "licence_read_ack": False, "approved_run": None},
    }
    if sel is not None:
        done = {e["path"] for e in entries}
        missing = [p for p in sel["manifest_paths"] if p not in done]
        marker["selection"] = {
            "include": sel["include"],
            "exclude": sel["exclude"],
            "partial": bool(missing),
            "manifest_file_count": len(sel["manifest_paths"]),
            "verified_file_count": len(entries),
            "unverified_files": missing,
            "scope": (
                "verified for the listed files only; the rest of the repository was NOT downloaded or verified"
                if missing
                else "every file in the manifest record is verified"
            ),
        }
    (root / ".verified.json").write_text(json.dumps(marker, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    scope = " (selected files only)" if sel is not None and marker["selection"]["partial"] else ""
    print(f"ok   {rec['id']} verified ({len(rec['files'])} files){scope}")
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
    ap.add_argument("--dataset", action="append", default=[], help="dataset id (repeatable)")
    ap.add_argument("--all-datasets", action="store_true", help="select every dataset")
    ap.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="GLOB",
        help="only files matching GLOB (repeatable); applied per selected repo; no match is refused",
    )
    ap.add_argument(
        "--exclude", action="append", default=[], metavar="GLOB", help="drop files matching GLOB (repeatable)"
    )
    ap.add_argument(
        "--i-have-read-the-licence",
        action="store_true",
        help="with --approved-run: allow --execute on records whose download_approved is false",
    )
    ap.add_argument("--approved-run", default=None, help="id of the approved run, recorded in .verified.json")
    ap.add_argument("--execute", action="store_true", help="actually download (default is a dry run)")
    ap.add_argument(
        "--margin-bytes", type=int, default=DEFAULT_MARGIN_BYTES, help="free-space safety margin (default 2 GiB)"
    )
    args = ap.parse_args(argv)
    dest = args.dest or default_dest()
    try:
        manifest = load_manifest(args.manifest)
        recs = select(manifest, args.model, args.tier, args.dataset, args.all_datasets)
        recs = apply_file_selection(recs, args.include, args.exclude)
    except ManifestError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.execute and not (args.model or args.tier or args.all or args.dataset or args.all_datasets):
        print("ERROR: --execute needs --model, --tier, --dataset, --all or --all-datasets", file=sys.stderr)
        return 1
    print(
        ("EXECUTE" if args.execute else "DRY RUN (nothing is downloaded; pass --execute to download)") + f" -> {dest}"
    )
    total, need = plan(recs, dest)
    unapproved = [r["id"] for r in recs if not _is_approved(r)]
    if unapproved:
        print(
            f"download_approved=false for {len(unapproved)} of {len(recs)} selected record(s): "
            "--execute refuses them unless BOTH --i-have-read-the-licence and --approved-run <id> are given"
        )
    free = disk_free(dest)
    print(
        f"total bytes: {total} ({_gib(total)}); still needed: {need} ({_gib(need)}); safety margin: {args.margin_bytes}"
    )
    print(
        f"free disk at destination: {free} ({_gib(free)}); {'fits' if free >= need + args.margin_bytes else 'DOES NOT FIT'}"
    )
    if not args.execute:
        return 0
    approval: dict[str, Any] | None = None
    ack = bool(args.i_have_read_the_licence)
    run_id = args.approved_run
    if unapproved:
        missing = []
        if not ack:
            missing.append("--i-have-read-the-licence")
        if run_id is None or not _RUN_ID.match(run_id):
            missing.append("--approved-run <id> (1-64 chars of letters, digits, . _ : -)")
        if missing:
            print(
                f"REFUSED: download_approved is false for {', '.join(unapproved)}; missing {' and '.join(missing)}",
                file=sys.stderr,
            )
            return EXIT_APPROVAL_REFUSED
    if ack or run_id:
        approval = {"licence_read_ack": ack, "approved_run": run_id}
    if free < need + args.margin_bytes:
        print(
            f"REFUSED: insufficient free space: need {need} + margin {args.margin_bytes}, have {free}", file=sys.stderr
        )
        return 2
    ok = True
    try:
        for rec in recs:
            rec_approval = {"download_approved": _is_approved(rec), **approval} if approval else None
            ok = fetch_model(dest, rec, opener, disk_free, args.margin_bytes, rec_approval) and ok
    except InsufficientSpace as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    return 0 if ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
