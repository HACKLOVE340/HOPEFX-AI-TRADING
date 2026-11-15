#!/usr/bin/env python3
"""Chip fills whose ground is a veil of their own ink: pin them to `--surface`.

## Why

`frontend/src/test/status_palette_tokens.test.ts` states the rule: a chip whose
background is `rgb(var(--role-rgb) / a)` lets the **page ground** through, and the light
page ground (`--bg` #f4f2ee) is dark enough that the composite lands under 4.5:1 — rows
measured at 4.08–4.34:1 on `/ml-ops`, `/audit`, `/teams`, `/elite`, `/ab-testing`. The
test derives a cap per role from the palette and allows two remedies: either lower the
alpha to that cap, or pin the tint to `var(--surface)`, which supplies its own lighter
ground so the page can no longer lighten it.

Pinning is the better remedy for a chip: it is deterministic (the chip's ground no longer
depends on what is behind it) and it keeps the tint visible at the strength the design
asked for. `var(--surface)` pins carry their own, larger caps, derived the same way.

## Fills, not borders

A border is not behind the glyph, so a border veil is neither a defect nor a thing to
cap. The head is read from the text immediately before the match — a `border`/`solid`
head is left alone, a `background`/`bg` head is a fill. Both `background:` and the
`{ bg: … }` style-map key are fills.

## Where the caps come from

The test computes them from both palettes with its own `capFor()`; the numbers here were
read off its failure messages and the F-126 table, which was derived the same way:

    role        page ground (--bg)   surface-pinned (--surface)
    loss              12%                    11%
    gain               6%                    14%
    warn               6%                    14%
    accent             7%                    15%
    info              10%                    17%
    ai-model          12%                    19%
    link              16%                    22%

A veil at or below the page-ground cap is left as it is: it is legal where it stands.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SRC = Path("frontend/src")

PAGE_GROUND_CAP = {
    "loss": 12,
    "gain": 6,
    "warn": 6,
    "accent": 7,
    "info": 10,
    "ai-model": 12,
    "link": 16,
    "bull": 6,
    "bear": 12,
}
SURFACE_CAP = {
    "loss": 11,
    "gain": 14,
    "warn": 14,
    "accent": 15,
    "info": 17,
    "ai-model": 19,
    "link": 22,
    "bull": 14,
    "bear": 11,
}

FILL = re.compile(r"rgb\(var\(--([a-z-]+)-rgb\)\s*/\s*(\.?\d+(?:\.\d+)?)\)")
HEAD = re.compile(r"(border[a-zA-Z]*|solid|outline|boxShadow|textShadow)\s*:?\s*[\"'`]?$")


def _is_fill(line: str, at: int) -> bool:
    """True when the match at *at* is a background, not a border."""
    head = line[:at]
    # the nearest property key wins: `background: 'x', border: 'rgb(...)'`
    keys = [(head.rfind(k), k) for k in ("background", "backgroundColor", "bg:", "bg :", "border", "solid", "outline")]
    best = max(keys)
    return best[0] != -1 and best[1] in ("background", "backgroundColor", "bg:", "bg :")


def _sweep_line(line: str) -> tuple[str, int]:
    count = 0

    def sub(m: re.Match[str]) -> str:
        nonlocal count
        role, alpha = m.group(1), float(m.group(2))
        pct = round(alpha * 100)
        if role not in PAGE_GROUND_CAP or not _is_fill(line, m.start()):
            return m.group(0)
        if pct <= PAGE_GROUND_CAP[role]:
            return m.group(0)  # legal where it stands
        count += 1
        return f"color-mix(in srgb, var(--{role}) {min(pct, SURFACE_CAP[role])}%, var(--surface))"

    return FILL.sub(sub, line), count


def run(root: Path, apply: bool) -> int:
    total, files = 0, 0
    for path in sorted((root / SRC).rglob("*.ts*")):
        rel = path.relative_to(root).as_posix()
        if ".test." in rel or "/test/" in rel or rel.endswith(".d.ts"):
            continue
        text = path.read_text(encoding="utf-8")
        out, n = [], 0
        for line in text.split("\n"):
            new, c = _sweep_line(line)
            out.append(new)
            n += c
        if n:
            files += 1
            total += n
            print(f"{'pinned' if apply else 'would pin'} {n:3} in {rel}")
            if apply:
                path.write_text("\n".join(out), encoding="utf-8")
    verb = "pinned" if apply else "to pin"
    print(f"codemod_pin_chip_veils: {total} fill(s) {verb} across {files} file(s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true", help="report without writing")
    args = ap.parse_args()
    return run(Path(args.root).resolve(), apply=not args.check)


if __name__ == "__main__":
    sys.exit(main())
