#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read Hub licence/gated metadata for repos and print the discovery-queue verdicts.

Usage: python scripts/hub_licence_intake.py [--json OUT] model:<owner/name> dataset:<owner/name> ...
Reads only public metadata (``/api/models`` or ``/api/datasets``); downloads no file.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.discovery import DiscoveryQueue, Kind
from ai.discovery.hub_intake import classify_hub_licence, hub_licence, intake_hub_metadata


def fetch_meta(kind: str, repo: str, timeout: float = 30.0) -> dict:
    url = f"https://huggingface.co/api/{'datasets' if kind == 'dataset' else 'models'}/{repo}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 - fixed https host
        return json.loads(resp.read(5_000_000))


def to_toml(rows: list[dict]) -> str:
    """TOML, one table per repo; each value line carries the detect-secrets pragma (shas and repo ids are not secrets)."""
    out = ["# Hub licence intake, written by scripts/hub_licence_intake.py. Hub licence = uploader's claim.\n"]
    for r in rows:
        out.append("[[repo]]\n")
        for k, v in r.items():
            val = "false" if v is False else "true" if v is True else json.dumps("" if v is None else str(v))
            out.append(f"{k} = {val}  # pragma: allowlist secret\n")
        out.append("\n")
    return "".join(out).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="+")
    ap.add_argument("--toml")
    args = ap.parse_args(argv)
    q = DiscoveryQueue()
    rows = []
    for spec in args.repos:
        kind, _, repo = spec.partition(":")
        try:
            meta = fetch_meta(kind, repo)
        except Exception as exc:
            rows.append({"repo": repo, "kind": kind, "error": type(exc).__name__})
            continue
        c = intake_hub_metadata(
            q, meta, submitted_by="hf-licence-intake", kind=Kind.DATASET if kind == "dataset" else Kind.MODEL
        )
        lic = hub_licence(meta)
        rows.append(
            {
                "repo": repo,
                "kind": kind,
                "revision": meta.get("sha"),
                "hub_licence": lic,
                "gated": meta.get("gated"),
                "verdict": classify_hub_licence(lic, gated=meta.get("gated")).value,
                "suggested": c.suggested.value if c.suggested else None,
            }
        )
    for r in rows:
        print(json.dumps(r))
    if args.toml:
        Path(args.toml).write_text(to_toml(rows), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
