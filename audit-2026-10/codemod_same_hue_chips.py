#!/usr/bin/env python3
"""F-105 — give a same-hue chip an ink and a fill that are different tokens.

    python3 audit-2026-10/codemod_same_hue_chips.py [--check]

34 places in `frontend/src` set an element's text colour and its background from
the *same* token:

    { color: 'var(--loss)', bg: 'var(--loss)' }
    { background: 'var(--loss)', border: '1px solid var(--loss)', color: 'var(--loss)' }

No theme can rescue that — the ink and the ground are the same value — and the
rendered pass sees it as a flat `1.00:1` on `/superadmin`, `/risk-calc`,
`/observability`, `/ai-strategy`, `/profile/:id` and `/master-control`.

**Why the fill is a neutral panel and not a tint of the hue.** The first version
of this codemod added `--gain-soft` / `--loss-soft` / `--warn-soft` and moved the
fill to those. The gate in `design_tokens.test.ts` then measured the tint the way
a browser composites it, and the answer was no: light `--gain` is 4.65:1 on its
bare worst ground, `--loss` 4.61 and `--warn` 4.62 — within a rounding error of
the 4.5 floor — so ANY same-hue tint pushes them under it, at every alpha down to
0.010. The three tokens were removed rather than shipped unusable, and the fill
became `var(--raised)`: the ink-on-ground pair that the F-38 gate has measured
since it was written. (Dark `--gain` and `--warn` do have headroom, and a tint
would work there — but a design that is legible in one theme and not the other is
the defect class this whole family belongs to, so there is one rule.)

The alternative for a saturated button (keep the fill, switch the ink to
`--on-danger`) was implemented and did not fire: none of these 57 sites has the
`cursor` + `padding` + `border` of a real button, they are chips, tone-map entries
and status panels. The branch is gone rather than left as a claim that never
executes.

A literal border sitting next to a token fill (e.g. `border: '1px solid #166534'`)
is deliberately NOT touched here: it is a colour literal, not a legibility defect,
and it is already counted by `scripts/frontend_colour_ratchet.py` and named in
F-103's remaining-work list.

`--check` reports what would change and exits 1 without writing.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

#: The hues whose solid token is used as both a fill and an ink. `accent` is not
#: in the list: `--accent-soft` exists, is genuinely lighter than the `--link`
#: ink that sits on it, and is measured by the gate.
HUES = ("gain", "loss", "warn")

#: The fill every one of these sites takes. `--raised` is a palette ground, so
#: the ink on it is a pair the F-38 gate measures on every run.
FILL = "var(--raised)"


#: A fill and an ink from the same hue, in one declaration block. Deliberately
#: narrow: it must see `background`/`bg` and `color` in the same `{…}` or `({…})`.
BLOCK = re.compile(r"\{[^{}]{0,600}?\}", re.S)


def same_hue_block(chunk: str) -> tuple[str, str] | None:
    fill = re.search(r"(?:background|bg)\s*:\s*'var\(--(gain|loss|warn)\)'", chunk)
    ink = re.search(r"(?<!background\s)(?<!background)(?<!bg)[\s,{](?:color)\s*:\s*'var\(--(gain|loss|warn)\)'", chunk)
    if fill and ink and fill.group(1) == ink.group(1):
        return fill.group(1), fill.group(0)
    return None


def transform(text: str, path: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    out = text
    for m in reversed(list(BLOCK.finditer(text))):
        chunk = m.group(0)
        hit = same_hue_block(chunk)
        if not hit:
            continue
        hue, fill_decl = hit
        # Neutral fill, solid ink. The ink keeps the hue, which is what carries
        # the meaning; the fill becomes a ground the ink is already measured
        # against, which is what makes the meaning readable.
        new_chunk = chunk.replace(fill_decl, fill_decl.replace(f"var(--{hue})", FILL), 1)
        notes.append(f"{path}: fill var(--{hue}) -> {FILL} (ink stays var(--{hue}))")
        out = out[: m.start()] + new_chunk + out[m.end():]
    return out, notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report only, write nothing")
    args = ap.parse_args()

    changed = 0
    notes: list[str] = []
    for p in sorted(SRC.rglob("*.tsx")):
        text = p.read_text()
        new, file_notes = transform(text, str(p.relative_to(ROOT)))
        if new != text:
            notes += file_notes
            changed += 1
            if not args.check:
                p.write_text(new)

    for n in notes:
        print("  " + n)
    print(f"\n{len(notes)} rewrite(s) across {changed} file(s)"
          + ("  (--check: nothing written)" if args.check else ""))
    if args.check and notes:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
