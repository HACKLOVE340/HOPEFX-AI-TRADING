# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Clamp a chip veil to what its own ink survives — in BOTH themes.

    python audit-2026-10/codemod_same_role_tint.py            # apply
    python audit-2026-10/codemod_same_role_tint.py --check    # exit 1 if any remain

## The defect

    { background: 'color-mix(in srgb, var(--loss) 12%, var(--surface))', color: 'var(--loss)' }

The ground is a tint of the ink. Lifting a surface toward its own ink always
costs contrast, and how much it costs depends on the *theme's* value for that ink:

    dark  --loss #e7595d on a 12 % veil over #14171b  ->  #2d1f23  ->  4.49:1
    light --loss #b52f34 on the same veil over #ffffff ->  #f0dfde  ->  4.71:1

So neither theme is uniformly "the strict case", which is the mistake this class
was built on: the gate derived its cap from the light palette and the dark theme
is stricter for `--loss`. Two more shapes of the same defect are handled here
because the dark render pass found them:

  * the ground pinned to a lighter sibling (`var(--raised)`) — a light ink loses
    most of its contrast to it: `rgb(var(--loss-rgb) / 0.12)` inside a card whose
    ground is `#1a1e24` renders `#33252b`, and `--loss` on that measured
    **4.16:1** on `/reliability`;
  * the translucent triplet form `rgb(var(--role-rgb) / N)`, whose ground is
    whatever the parent happens to be, so it is neither reproducible nor gate-able
    until it is written as an opaque mix.

## What this writes

`color-mix(in srgb, var(--role) <cap>%, var(--surface))` — pinned to `--surface`,
clamped to the cap that holds in both themes. The cap is computed from the two
palette blocks in `frontend/src/index.css` (comments stripped: the first
occurrence of the light selector is a comment about the dark one) with the same
arithmetic as `frontend/src/test/status_palette_tokens.test.ts`, so the fixer and
the gate cannot disagree about the number. Only the veil range is touched: <= 5 %
is a glow and >= 25 % is a scrim. A tint under a *different* role's ink is not
this defect and is left alone.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parent.parent
SRC: Final = REPO / "frontend" / "src"
CSS: Final = SRC / "index.css"
FLOOR: Final = 4.5
ROLES: Final = ("gain", "loss", "warn", "accent", "ai-model", "info", "link")

#: `color-mix(in srgb, var(--role) P%, var(--<ground>))` — ts style object or the
#: underscore spelling Tailwind requires.
VEIL: Final = re.compile(
    r"color-mix\(in[_ ]srgb,\s*var\(--([a-z0-9-]+)\)\s*(\d+(?:\.\d+)?)%\s*,\s*"
    r"var\(--(surface|raised|sunken|bg)\)\s*\)"
)

#: The translucent triplet form: `rgb(var(--role-rgb) / N)`.
RGB_VEIL: Final = re.compile(r"rgb\(\s*var\(--([a-z0-9-]+)-rgb\)\s*/\s*(\d*\.?\d+)\s*\)")


def palette(selector: str) -> dict[str, str]:
    css = re.sub(r"/\*[\s\S]*?\*/", "", CSS.read_text())
    at = css.index(selector)
    open_at = css.index("{", at)
    depth, i = 0, open_at
    while i < len(css):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                break
        i += 1
    return {m[1]: m[2].strip() for m in re.finditer(r"(--[a-z0-9-]+):\s*([^;]+);", css[open_at + 1 : i])}


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.strip()
    if not h.startswith("#") or len(h) < 7:
        return (255, 255, 255)
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))


def _lin(c: int) -> float:
    x = c / 255
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _lum(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def ratio(a: str, b: str) -> float:
    la, lb = _lum(_rgb(a)), _lum(_rgb(b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def tint(ink: str, alpha: float, ground: str) -> str:
    r1, g1, b1 = _rgb(ink)
    r2, g2, b2 = _rgb(ground)
    pair = ((r1, r2), (g1, g2), (b1, b2))
    return "#{:02x}{:02x}{:02x}".format(*(round(a * alpha + b * (1 - alpha)) for a, b in pair))


def caps() -> dict[tuple[str, str], float]:
    """Largest veil that keeps the role's own ink legible in BOTH themes."""
    dark, light = palette(":root,"), palette(':root[data-theme="light"]')
    out: dict[tuple[str, str], float] = {}
    for role in ROLES:
        for ground_token in ("--surface", "--raised", "--sunken", "--bg"):
            best = 0.0
            for step in range(1, 41):
                alpha = step / 100
                ok = True
                for pal in (dark, light):
                    ink = pal.get(f"--{role}", "")
                    ground = pal.get(ground_token, "#ffffff")
                    if not ink or ratio(ink, tint(ink, alpha, ground)) < FLOOR + 0.05:
                        ok = False
                        break
                if ok:
                    best = alpha
            out[(role, ground_token)] = best
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    cap = caps()
    total, touched = 0, []
    for path in sorted([*SRC.rglob("*.tsx"), *SRC.rglob("*.ts")]):
        if "/test/" in str(path):
            continue
        text = path.read_text()
        lines = text.splitlines()
        changed = False
        for i, line in enumerate(lines):  # noqa: B007 — `line` is deliberately NOT used: the PLR1736 note below explains why the body re-reads `lines[i]`.
            # Three lines, not two: the ink for a chip written as a conditional can
            # sit two lines above its ground (`TeamsPage`'s status chip reads
            # `color: … ? 'var(--gain)' : 'var(--loss)` on one line and the pair of
            # pinned mixes below it).
            window = "\n".join(lines[max(0, i - 3) : i + 2])
            for pattern, kind in ((VEIL, "mix"), (RGB_VEIL, "rgb")):
                for m in pattern.finditer(lines[i]):  # noqa: PLR1736 — NOT equivalent to the enumerate snapshot: the VEIL pass rewrites `lines[i]` in place, and the RGB_VEIL pass must scan the REWRITTEN line. This instrument is frozen (F-126: its output landed and was accepted on builds #8/#9); the snapshot would silently change what it matches.
                    role = m.group(1)
                    pct = float(m.group(2)) * 100 if kind == "rgb" else float(m.group(2))
                    if role not in ROLES or pct <= 5 or pct >= 25:
                        continue
                    # the veil must sit under its OWN role ink, in this window
                    if f"var(--{role})" not in window.replace(m.group(0), ""):
                        continue
                    # A border is not behind the glyph: the gate reads the same way,
                    # and without this the codemod re-clamps a border veil the gate
                    # deliberately ignores.
                    head = lines[i][: m.start()]  # noqa: PLR1736 — same reason as the finditer above: re-read the line the previous pattern pass may have rewritten.
                    if head.rfind("border") > max(head.rfind("background"), head.rfind("backgroundColor")):
                        continue
                    allowed = cap.get((role, "--surface"), 0) * 100
                    if pct <= allowed:
                        continue
                    # Pin the ground to `--surface`: not to a lighter sibling (a light
                    # ink loses most of its contrast to `--raised`) and not to whatever
                    # the parent happens to be (the `-rgb` form). An opaque mix is what
                    # makes the reading reproducible — and gate-able.
                    replacement = f"color-mix(in srgb, var(--{role}) {allowed:.0f}%, var(--surface))"
                    total += 1
                    if args.check:
                        print(f"  {path.relative_to(REPO)}:{i + 1} {m.group(0)} -> {replacement}")
                        continue
                    lines[i] = lines[i].replace(m.group(0), replacement, 1)
                    changed = True
        if changed:
            path.write_text("\n".join(lines) + ("\n" if text.endswith("\n") else ""))
            touched.append(str(path.relative_to(REPO)))

    if args.check:
        print(f"\n{total} veil(s) above their own ink's two-theme cap" if total else "\n0 veils above cap")
        return 1 if total else 0
    for rel in touched:
        print(f"  clamped {rel}")
    print(f"\n{total} veil(s) clamped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
