#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Download pinned Hugging Face files into the model cache, verified by sha256.

Usage: python scripts/fetch_hf_models.py --group retrieval [--group ...] | --list
Refuses any file that would leave less than 4 GB free (``ai.hf_models.pins``).
Deliberately not ``hf_hub_download``: that keeps a second copy under ~/.cache.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ai.hf_models.registry  # noqa: F401  (registers every group's pins)
from ai.hf_models import pins


def _stream(url: str, timeout: float) -> Iterator[bytes]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 - pinned https URL, sha256-verified
        while chunk := resp.read(1 << 20):
            yield chunk


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", action="append", default=[])
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list or not args.group:
        for group, keys in sorted(pins.GROUPS.items()):
            size = sum(pins.PINS[k].size for k in keys)
            print(f"{group:16s} {size / 1e6:9.1f} MB  {', '.join(keys)}")
        return 0
    failed = 0
    for group in args.group:
        for key in pins.GROUPS.get(group, ()):
            p = pins.PINS[key]
            try:
                path = pins.fetch(key, opener=_stream)
                print(f"ok   {key}  {p.repo}@{p.revision[:12]}  sha256={p.sha256[:16]}  licence={p.licence} -> {path}")
            except Exception as exc:
                failed += 1
                print(f"FAIL {key}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
