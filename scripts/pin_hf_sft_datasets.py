#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Pin the Hugging Face instruction datasets for the assistant LoRA, refusing any that fail the rules.

Reads the candidates in ``ml/finetune/hf_sft_datasets.json``, asks the Hugging Face API
for each dataset's current commit, card licence and file list (metadata only, no
credentials), and writes a pinned list that ``scripts/fetch_model_manifest.py`` can fetch
from with every file hash verified (``--manifest <pinned> --dataset <id>``).

A candidate is REFUSED, with the reason recorded, when:

* its card licence is missing, not exactly one value, not in the training allowlist
  (apache-2.0, mit, cc-by-4.0, cc0-1.0), or not the licence the candidate list expects;
* it is gated or private, or its id matches the exclusions of
  ``scripts/build_model_manifest.py`` (CANDOR, Dukascopy, trading or user data), or it
  is one of that script's KNOWN_UNRESOLVED ids;
* no file matches its ``include`` patterns, or a file has no verifiable hash.

The pinned file copies the model records of ``ml/model_manifest/manifest.json`` because
the fetch script requires a manifest with models; only ``--dataset`` selections are
fetched from it. Exit 0 when at least one candidate was pinned, 1 when none was, 2 on a
usage error. Run on the Colab runtime; this repository's own session cannot reach the
Hub.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_model_manifest as bmm

CANDIDATES = REPO_ROOT / "ml" / "finetune" / "hf_sft_datasets.json"
MAIN_MANIFEST = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
#: Hard cap per dataset, whatever the candidate list asks (keeps a Colab disk and run sane).
MAX_DATASET_BYTES = 6 * 1024**3


class Refused(ValueError):
    pass


def _matches(path: str, patterns: list[str]) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, p) or ("/" not in p and fnmatch.fnmatchcase(name, p)) for p in patterns)


def pin_one(cand: dict[str, Any], api: dict[str, Any], allowlist: frozenset[str]) -> dict[str, Any]:
    ds_id = cand["id"]
    try:
        bmm._refuse_excluded(ds_id)
    except bmm.ManifestRefused as exc:
        raise Refused(str(exc)) from exc
    if ds_id in bmm.KNOWN_UNRESOLVED:
        raise Refused(f"{ds_id}: unresolved licence ({bmm.KNOWN_UNRESOLVED[ds_id]})")
    if api.get("private"):
        raise Refused(f"{ds_id}: private dataset")
    if api.get("gated"):
        raise Refused(f"{ds_id}: gated dataset ({api.get('gated')!r})")
    sha = api.get("sha")
    if not isinstance(sha, str) or not bmm._SHA1.match(sha):
        raise Refused(f"{ds_id}: API response lacks a 40-char revision sha")
    raw = (api.get("cardData") or {}).get("license")
    if isinstance(raw, list):
        if len(raw) != 1:
            raise Refused(f"{ds_id}: card licence must be exactly one value, got {raw!r}")
        raw = raw[0]
    licence = raw.strip().lower() if isinstance(raw, str) else ""
    if not licence:
        raise Refused(f"{ds_id}: card has no licence")
    if licence not in allowlist:
        raise Refused(f"{ds_id}: licence {licence!r} is not allowed for training (allowed: {sorted(allowlist)})")
    if licence != cand["expected_licence"].lower():
        raise Refused(f"{ds_id}: card licence {licence!r} differs from the expected {cand['expected_licence']!r}")
    chosen = [s for s in api.get("siblings") or [] if _matches(str(s.get("rfilename", "")), list(cand["include"]))]
    if not chosen:
        raise Refused(f"{ds_id}: no file matches {cand['include']}")
    try:
        files = sorted((bmm._file_record(ds_id, s) for s in chosen), key=lambda f: f["path"])
    except bmm.ManifestRefused as exc:
        raise Refused(str(exc)) from exc
    kept, total = [], 0
    for f in files:
        if total + f["size"] > MAX_DATASET_BYTES:
            break
        kept.append(f)
        total += f["size"]
    if not kept:
        raise Refused(f"{ds_id}: first matching file alone exceeds {MAX_DATASET_BYTES} bytes")
    return {
        "id": ds_id,
        "purpose": "sft",
        "area": cand["area"],
        "revision": sha,
        "licence": licence,
        "licence_source": "dataset card (cardData.license); a dataset rarely ships a LICENSE file",
        "gated": False,
        "files": kept,
        "total_bytes": total,
        "max_examples": int(cand["max_examples"]),
        "download_approved": False,
    }


def pin(
    candidates_path: Path, fetcher: Callable[[str], dict[str, Any]], main_manifest: Path = MAIN_MANIFEST
) -> dict[str, Any]:
    spec = json.loads(candidates_path.read_text(encoding="utf-8"))
    allowlist = frozenset(x.lower() for x in spec["training_licence_allowlist"])
    if not allowlist <= {"apache-2.0", "mit", "cc-by-4.0", "cc0-1.0"} | {x for x in allowlist if x.startswith("bsd-")}:
        raise SystemExit("REFUSED: the training allowlist names a licence outside directive 63.3's permissive set")
    pinned, refused = [], []
    for cand in spec["candidates"]:
        try:
            pinned.append(pin_one(cand, fetcher(cand["id"]), allowlist))
        except Refused as exc:
            refused.append({"id": cand["id"], "reason": str(exc)})
        except Exception as exc:  # network or API shape: recorded per dataset, never silently skipped
            refused.append({"id": cand["id"], "reason": f"metadata fetch failed: {type(exc).__name__}: {exc}"})
    main = json.loads(main_manifest.read_text(encoding="utf-8"))
    return {
        "schema_version": 1,
        "source": "huggingface.co",
        "note": "pinned for the assistant LoRA only; models are copied from manifest.json so the fetch script accepts the file",
        "models": main["models"],
        "datasets": pinned,
        "refused": refused,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--candidates", type=Path, default=CANDIDATES)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    result = pin(args.candidates, bmm.dataset_http_fetcher())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for d in result["datasets"]:
        print(f"PINNED  {d['id']} @ {d['revision'][:12]} licence={d['licence']} bytes={d['total_bytes']}")
    for r in result["refused"]:
        print(f"REFUSED {r['id']}: {r['reason']}")
    return 0 if result["datasets"] else 1


if __name__ == "__main__":
    sys.exit(main())
