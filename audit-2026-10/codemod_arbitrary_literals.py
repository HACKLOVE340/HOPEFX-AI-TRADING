# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tokenise the last fixed colours that hide inside Tailwind arbitrary classes.

    python audit-2026-10/codemod_arbitrary_literals.py            # apply
    python audit-2026-10/codemod_arbitrary_literals.py --check    # exit 1 if any remain

## Why this class survived every earlier sweep

`ground_literal_ink.test.ts` reads declaration blocks and `codemod_dark_grounds.py`
reads quoted literals in style objects. Neither looks inside a `className`
string, and that is where these hide:

    className="... bg-[#0a0f1a] border border-accent-soft ..."

Tailwind compiles `bg-[#0a0f1a]` into an opaque dark fill that no theme can
change. The render pass found them the only way they can be found -- by
measuring a page and reading the ground a failing row actually composited to:
`/trade` reported a shortcut bar labelled "Watchlist" at 2.37:1 because its
ground was `#0c1a2e` in the light theme, and `/dashboard` reported four quick
links at 1.82:1 on `#1e293b/50`.

The mapping follows the role the literal was playing, not its appearance.

## Not included, on purpose

`accent-*` values in `Trading.tsx` are slider tracks, not grounds, but they are
the same defect (a blue that ignores the brand token) and are mapped too. What
is deliberately left alone: the brand marks exempted in the colour ratchet
(`#f7931a` BTC, `#627eea` ETH, `#26a17b` USDT) and any literal inside a
`<canvas>`/charting-library option object, where the value is data handed to a
renderer rather than CSS painted by the theme.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parent.parent
SRC: Final = REPO / "frontend" / "src"

#: class-literal -> token class. Longest first, so `bg-[#1e293b]/50` is not
#: eaten by the bare `bg-[#1e293b]` rule.
MAP: Final[list[tuple[str, str]]] = [
    ("bg-[#1e293b]/50", "bg-hover"),
    ("bg-[#1d4ed8]/30", "bg-[rgb(var(--info-rgb)/0.3)]"),
    ("bg-[#4338ca]/20", "bg-[rgb(var(--ai-model-rgb)/0.18)]"),
    ("bg-[#0a0f1a]", "bg-sunken"),
    ("bg-[#0b1220]", "bg-sunken"),
    ("bg-[#060f1e]", "bg-sunken"),
    ("bg-[#0c1a2e]", "bg-raised"),
    ("bg-[#1e1b4b]", "bg-[rgb(var(--ai-model-rgb)/0.18)]"),
    ("bg-[#243447]", "bg-raised"),
    ("bg-[#263548]", "bg-raised"),
    ("bg-[#2d4a6b]", "bg-raised"),
    ("border-[#2d4a6b]", "border-edge-strong"),
    ("border-[#4338ca]", "border-edge-strong"),
    ("accent-[#3b82f6]", "accent-[var(--focus)]"),
]

TOKEN_CLASS: Final = re.compile(r"(?:bg|border|text|accent|from|to|via|fill|stroke|ring)-\[[^\]]+\]")


def apply(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for literal, token in MAP:
        n = text.count(literal)
        if n:
            counts[literal] = counts.get(literal, 0) + n
            text = text.replace(literal, token)
    return text, counts


def targets() -> list[Path]:
    out = []
    for path in sorted(SRC.rglob("*.ts*")):
        if path.suffix not in (".ts", ".tsx") or path.parts[-2] == "test":
            continue
        out.append(path)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    total = 0
    for path in targets():
        text = path.read_text()
        new, counts = apply(text)
        if not counts:
            continue
        rel = path.relative_to(REPO)
        for literal, n in sorted(counts.items()):
            print(f"  {rel}: {n} x {literal} -> {dict(MAP)[literal]}")
            total += n
        if not args.check:
            path.write_text(new)
    if args.check:
        print(f"\n{total} arbitrary colour literals remain")
        return 1 if total else 0
    print(f"\n{total} arbitrary colour literals tokenised")

    # A leftover check that is independent of the mapping: anything still written
    # as an arbitrary colour class is a colour the theme cannot move, whether or
    # not it is in MAP.
    leftover: list[str] = []
    for path in targets():
        for i, line in enumerate(path.read_text().splitlines(), 1):
            for m in TOKEN_CLASS.finditer(line):
                # a `var(...)` reference IS the token mechanism; only a literal is a finding
                if re.search(r"#[0-9a-fA-F]{3,8}", m.group(0)) or re.search(r"rgba?\(\s*\d", m.group(0)):
                    leftover.append(f"  {path.relative_to(REPO)}:{i}: {m.group(0)}")
    if leftover:
        print("\nstill arbitrary (not in the mapping -- review, do not assume):")
        print("\n".join(leftover))
    return 0


if __name__ == "__main__":
    sys.exit(main())
