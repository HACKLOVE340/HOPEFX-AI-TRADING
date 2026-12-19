#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""List or release suspended vol-target trimmer accounts (ADR 0072, design s.9a).

A trim whose broker outcome is unknown suspends that account's trimmer. Check
the position with the broker first, then release:

    python scripts/vol_target_trim_release.py --list
    python scripts/vol_target_trim_release.py --release <account> --actor <you>

The idempotency key of the unknown trim stays reserved. Release does not verify
broker reconciliation, worker quiescence, or an authenticated operator identity.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from risk.vol_target_trim import TrimState


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state", default=None, help="state file (default VOL_TARGET_TRIM_STATE)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--release", metavar="ACCOUNT")
    ap.add_argument("--actor", default="")
    args = ap.parse_args(argv)
    state = TrimState(args.state)
    if args.release:
        if not args.actor.strip():
            print("--actor is required: the release is recorded with who made it", file=sys.stderr)
            return 2
        observed = state.suspended(args.release)
        released = bool(observed) and state.release(args.release, args.actor.strip(), observed)
        print(json.dumps({"account": args.release, "released": released}))
        return 0 if released else 1
    print(json.dumps({"suspended": state.suspended_accounts()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
