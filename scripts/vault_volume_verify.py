#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Check a vault layout written by vault_volume_setup.py. Reports; never repairs.

    python scripts/vault_volume_verify.py --root /Volumes/vaultA --root /Volumes/vaultB

Checks the 0700/0600 modes, that each config still matches its manifest hash,
that every root carries the same config, devices (A and B apart) and free space.
Object integrity is the resumable scrub in ai/data_platform/volume.py::scrub.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.data_platform.volume_setup import verify


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", action="append", required=True)
    args = ap.parse_args(argv)
    res = verify(plan_roots=args.root)
    for w in res.warnings:
        print("NOTE " + w)
    for p in res.problems:
        print("PROBLEM " + p, file=sys.stderr)
    print("ok" if res.ok else "FAILED")
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
