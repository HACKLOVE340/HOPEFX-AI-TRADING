#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Check or deliberately re-approve the content pins of the assistant's reference corpus.

    python scripts/corpus_pins.py --check
    python scripts/corpus_pins.py --reapprove --actor <you> --reason "<why this text is fine to quote>"

The pins are ``ai/assistant/corpus_pins.toml``. Text that no longer matches its
pin is dropped from chat until it is re-approved, so run ``--reapprove`` in the
SAME commit as the edit. ``--reapprove`` records the actor and reason beside
each changed pin; ``--source`` limits it to named source ids.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="exit 1 if any source differs from its pin")
    mode.add_argument("--reapprove", action="store_true", help="pin the current text (needs --actor and --reason)")
    ap.add_argument("--actor", default="")
    ap.add_argument("--reason", default="")
    ap.add_argument("--source", action="append", help="only this source id (repeatable)")
    args = ap.parse_args(argv)

    from ai.assistant import corpus_sources as cs

    if args.check:
        st = cs.pin_status()
        for key in ("drifted", "unpinned"):
            for sid in st[key]:
                print(f"{key}: {sid}")
        print(f"{len(st['current'])} current, {len(st['drifted'])} drifted, {len(st['unpinned'])} unpinned")
        return 1 if st["drifted"] or st["unpinned"] else 0
    try:
        changed = cs.write_pins(actor=args.actor, reason=args.reason, sources=args.source)
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    for sid in changed:
        print(f"re-approved {sid} (actor={args.actor!r})")
    print(f"{len(changed)} pin(s) changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
