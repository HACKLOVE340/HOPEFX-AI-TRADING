#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lay out the vault on the owner's volume: locations A and B. DRY RUN unless --apply.

    python scripts/vault_volume_setup.py \\
        --location-a /Volumes/vaultA:35TB --location-b /Volumes/vaultB:35TB \\
        [--reserve-fraction 0.05] [--reserve-absolute 500GB] [--apply]

A location may be given several roots (repeat the flag). Checks: absolute,
non-system paths outside the repository; each root a mount point (warning);
A and B on different devices (warning); enough free space (error); total at
most 70 TB. With --apply it writes hopefx-vault/ (0700) with the config and
its manifest (0600) under every root. It never touches the network.
"""

from __future__ import annotations

import argparse
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.data_platform.volume import LocationSpec, Reserve, RootSpec, VolumePlan, parse_size
from ai.data_platform.volume_setup import setup


def _roots(values: list[str]) -> tuple[RootSpec, ...]:
    out = []
    for v in values:
        path, _, size = v.rpartition(":")
        if not path or not size:
            raise SystemExit(f"expected PATH:SIZE, got {v!r}")
        out.append(RootSpec(path, parse_size(size)))
    return tuple(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--location-a", action="append", required=True, metavar="PATH:SIZE")
    ap.add_argument("--location-b", action="append", required=True, metavar="PATH:SIZE")
    ap.add_argument("--reserve-fraction", default="0.05")
    ap.add_argument("--reserve-absolute", default="0")
    ap.add_argument("--apply", action="store_true", help="write the layout (default: dry run)")
    args = ap.parse_args(argv)
    reserve = Reserve(Fraction(args.reserve_fraction), parse_size(args.reserve_absolute))
    plan = VolumePlan(
        (LocationSpec("A", _roots(args.location_a), reserve), LocationSpec("B", _roots(args.location_b), reserve))
    )
    res = setup(plan, apply=args.apply)
    for a in res.actions:
        print(("DO   " if args.apply and res.ok else "PLAN ") + a)
    for w in res.warnings:
        print("WARNING " + w)
    for e in res.errors:
        print("ERROR " + e, file=sys.stderr)
    print("applied" if res.applied else ("dry run: nothing written" if res.ok else "refused: nothing written"))
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
