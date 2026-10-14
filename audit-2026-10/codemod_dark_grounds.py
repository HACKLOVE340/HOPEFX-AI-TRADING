# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tokenise the remaining fixed dark grounds (F-103 / F-111 / F-116).

    python audit-2026-10/codemod_dark_grounds.py            # apply
    python audit-2026-10/codemod_dark_grounds.py --check    # exit 1 if anything remains

## What this is for

`frontend/src/test/ground_literal_ink.test.ts` asks one question of every
declaration block: *is the ground a fixed dark value while the ink follows the
theme?* It was written after the light-theme pass found the sign-in page at
**1.07:1** — the theme's near-black ink on a `#070b14` ground that never moved.
With the rule in place the tree still held 37 sites, and this script is the
mapping applied to each of them.

## The mapping, and why each row means what it says

The literal is replaced by the token whose ROLE it was already playing:

| literals | role it was playing | token |
|---|---|---|
| `#020817` `#050d1a` `#060d18` `#070d17` `#0a0f1a` `#060f1e` | the deep canvas under a panel | `var(--sunken)` |
| `#0b1322` `#0c1a2e` `#0d1728` `#0f1f35` `#16233a` `#24334b` | a raised panel, one step off the page | `var(--raised)` |
| `#2a1215` `#2d0a0a` `#1a0a0a` | a loss wash | `rgb(var(--loss-rgb) / .10)` |
| `#451a03` `#1e1b0b` | a warning wash | `rgb(var(--warn-rgb) / .12)` |
| `#0f2a1a` `#166534` | a gain wash | `rgb(var(--gain-rgb) / .12)` |
| `#1e1040` `#2e1065` | an AI/inference wash | `rgb(var(--ai-model-rgb) / .18)` |
| `#000` | a scrim over media | `rgba(0, 0, 0, .55)` |

A wash becomes a translucent tint of the semantic role rather than an opaque
dark colour, because that is what it is: the fill is the role at low alpha over
whatever ground the theme supplies. Inside the `[data-surface="ai"]` scope the
same tokens resolve to the instrument palette, so a chart-bot panel that is
deliberately dark stays dark *and* stays legible — the scope, not a literal, is
what makes it dark (F-111's "needs a scope or the theme's ground").

Byte-identical literals in two places are both replaced; the count is reported
per file so a partial match is visible rather than assumed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parent.parent
SRC: Final = REPO / "frontend" / "src"

#: literal -> replacement. Order matters only for reporting.
MAP: Final[dict[str, str]] = {
    # deep canvas
    "#020817": "var(--sunken)",
    "#050d1a": "var(--sunken)",
    "#060d18": "var(--sunken)",
    "#070d17": "var(--sunken)",
    "#0a0f1a": "var(--sunken)",
    "#060f1e": "var(--sunken)",
    # raised panel
    "#0b1322": "var(--raised)",
    "#0c1a2e": "var(--raised)",
    "#0d1728": "var(--raised)",
    "#0f1f35": "var(--raised)",
    "#16233a": "var(--raised)",
    "#24334b": "var(--raised)",
    # semantic washes — translucent, so they follow the role in any theme
    "#2a1215": "rgb(var(--loss-rgb) / .10)",
    "#2d0a0a": "rgb(var(--loss-rgb) / .10)",
    "#1a0a0a": "rgb(var(--loss-rgb) / .10)",
    "#451a03": "rgb(var(--warn-rgb) / .12)",
    "#1e1b0b": "rgb(var(--warn-rgb) / .12)",
    "#0f2a1a": "rgb(var(--gain-rgb) / .12)",
    "#166534": "rgb(var(--gain-rgb) / .12)",
    "#1e1040": "rgb(var(--ai-model-rgb) / .18)",
    "#2e1065": "rgb(var(--ai-model-rgb) / .18)",
    # a media scrim
    "#000": "rgba(0, 0, 0, .55)",
}

#: Only quoted literals are touched: an unquoted `#hex` in a comment is prose,
#: and a replacement that drops the quotes from a style value is a syntax error
#: (this audit has made that mistake twice — `tsc` caught it both times).
QUOTED: Final = re.compile(r"'((?:#[0-9a-fA-F]{3,8})|#000)'")


def replace_in_file(path: Path, dry: bool) -> dict[str, int]:
    text = path.read_text()
    counts: dict[str, int] = {}

    def sub(m: re.Match[str]) -> str:
        literal = m.group(1)
        token = MAP.get(literal)
        if token is None:
            return m.group(0)
        counts[literal] = counts.get(literal, 0) + 1
        return f"'{token}'"

    new = QUOTED.sub(sub, text)
    if counts and not dry:
        path.write_text(new)
    return counts


def targets() -> list[Path]:
    out: list[Path] = []
    for path in sorted(SRC.rglob("*.ts*")):
        if path.suffix not in (".ts", ".tsx"):
            continue
        if path.parts[-2] == "test":
            continue
        out.append(path)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="report leftovers, change nothing")
    args = ap.parse_args()

    total = 0
    per_literal: dict[str, int] = {}
    for path in targets():
        counts = replace_in_file(path, dry=args.check)
        if not counts:
            continue
        rel = path.relative_to(REPO)
        for literal, n in sorted(counts.items()):
            per_literal[literal] = per_literal.get(literal, 0) + n
            total += n
            print(f"  {rel}: {n} x {literal} -> {MAP[literal]}")
    if args.check:
        left = sum(per_literal.values())
        print(f"\nwould replace {left} literals" + (f" ({len(per_literal)} distinct)" if left else ""))
        return 1 if left else 0
    print(f"\n{total} literals replaced across {len(per_literal)} distinct values")
    return 0


if __name__ == "__main__":
    sys.exit(main())
