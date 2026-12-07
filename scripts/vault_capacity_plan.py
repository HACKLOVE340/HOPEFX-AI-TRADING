#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Print the vault capacity plan: what is planned, what is measured, what backups cost in space.

    python scripts/vault_capacity_plan.py --capacity 50TB [--irreplaceable 40GB]

It reads nothing from disk, downloads nothing and invents no price.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.data_platform.volume import capacity_plan_text, parse_size


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--capacity", default="50TB", help="volume capacity, e.g. 50TB or 70TB")
    ap.add_argument("--irreplaceable", default="0", help="irreplaceable bytes to show doubled, e.g. 40GB")
    args = ap.parse_args(argv)
    print(capacity_plan_text(parse_size(args.capacity), parse_size(args.irreplaceable)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
