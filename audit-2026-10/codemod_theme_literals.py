#!/usr/bin/env python3
"""F-103 — theme literals: a dark palette colour written where a role belongs.

The dark theme's palette had been hard-coded into ~50 sites: a Tailwind neutral
literal (`#334155` slate-700, `#475569` slate-600, `#374151` gray-700) or a
state colour from the dark ramp (`#431407`, `#05200e`, `#166534`, `#f87171`,
`#60a5fa*`, `#26a17b*`). In the light theme those sites painted a dark ground, a
near-black border or a dark hover while every neighbouring element used the
themed token. Six of them were *imperative* writes — `onMouseEnter={…style
.borderColor = '#334155'}` — so hover and blur put the dark theme back for the
duration of the interaction, which is the class a static style-object scan
misses and a rendered census can only catch by hovering.

Replacement is position-aware:

  border / borderColor / background  ->  var(--border-strong)
  color / style.color                ->  var(--text-muted)
  `var(--border, #334155)`           ->  var(--border)      (declared token wins)
  status functions ('offline')       ->  var(--text-dim)

A literal inside a comment is not a site (the repo learned this on F-125: a
message literal failed the undeclared-token gate). PINNED lists the literals
that are correct as they stand, each with its reason; --check verifies the pins
are still present so a pin cannot quietly disappear.

Usage:  python3 codemod_theme_literals.py [--check]
Exit 1 under --check when anything is left to do.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

# literal -> replacement, applied everywhere in code (not in comments)
REPLACE: dict[str, str] = {
    "#334155": "border-roles",          # position decides: border vs text (below)
    "#33415518": "rgb(var(--slate-700-rgb) / 0.09)",
    "#374151": "var(--border-strong)",
    "#475569": "var(--text-dim)",
    "#431407": "color-mix(in srgb, var(--warn) 14%, var(--surface))",
    "#05200e": "color-mix(in srgb, var(--gain) 12%, var(--surface))",
    "#166534": "var(--gain)",
    "#f87171": "var(--loss)",   # an ink, not a veil
    "rgba(248,113,113,0.1)": "rgb(var(--loss-rgb) / 0.10)",
    "#60a5fa1a": "rgb(var(--link-rgb) / 0.10)",
    "#60a5fa3a": "rgb(var(--link-rgb) / 0.23)",
    "#26a17b22": "color-mix(in srgb, var(--coin-usdt) 13%, var(--surface))",
    "#26a17b": "var(--coin-usdt)",
}

# file -> literal -> reason it stays
PINNED: dict[str, dict[str, str]] = {
    "components/GlobalAttackMap.tsx": {
        "#1e293b": "Leaflet popup chrome over the dark basemap; the tiles are the ground",
        "#334155": "popup border — same chrome",
        "#f1f5f9": "popup ink — same chrome",
    },
    "pages/AIIntelligence.tsx": {
        "#20304a": "AI command-centre glass panel — a deliberate dark surface",
        "#253552": "same panel family (control chip)",
        "#21334d": "same panel family (grid line)",
        "#2a4164": "same panel family (workspace frame)",
        "#1a3157": "same panel family (nested group)",
    },
    "components/intelligence/VisualIntelligenceWorkspaces.tsx": {
        "#20304a": "the same command-centre panel, shared with the workspaces",
    },
    "hub/SurfaceView.tsx": {
        "rgba(16,26,44,.92)": "hub hull — a surface, not text",
        "rgba(11,19,34,.92)": "hub hull, second stop of the same gradient",
    },
    "components/CandleChart.tsx": {
        "#334155": "lightweight-charts border price for the dark branch — a canvas "
                   "config cannot read var(); the `isDark ?` selects the theme",
        "#cbd5e1": "the light branch of the same decision",
        "#475569": "chart textColor for the light branch — same canvas rule",
    },
    "hub/a11yContrast.ts": {
        "#475569": "an evidence registry: the known-bad class value with the contrast "
                   "it measured. Replacing it would corrupt the audit table",
    },
    "features/chart-bot/utils/design-tokens.ts": {
        "#fbbf24": "chart-bot canvas palette table (mid-conversion: roles are tokens, "
                   "the panel greys are not). A canvas cannot read var()",
    },
    "features/chart-bot/types/nuclear.ts": {
        "#fbbf24": "the chart-bot palette types — same canvas constraint",
    },
}

BORDER_ROLE = "var(--border-strong)"
TEXT_ROLE = "var(--text-muted)"


def strip_comments(text: str) -> str:
    """Blank out /* */ and // comments, preserving length so offsets stay put."""
    out = re.sub(r"/\*[\s\S]*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    return re.sub(r"(?m)//[^\n]*", lambda m: " " * len(m.group(0)), out)


def role_for(line: str, at: int, literal: str) -> str:
    """Which role the literal is standing in for, from its position on the line."""
    if literal != "#334155":
        return REPLACE[literal]
    before = line[:at]
    tail = before[-48:]
    if re.search(r"(border|Border)[A-Za-z]*\s*[:=]\s*[`'\"]?[^`'\"]*$", tail) and not re.search(r"color\s*[:=]", tail):
        return BORDER_ROLE
    if re.search(r"(color|fill|stroke)[A-Za-z]*\s*[:=]\s*[`'\"]?[^`'\"]*$", tail):
        return TEXT_ROLE
    if re.search(r"style\.(color|fill|stroke)\s*=\s*", tail):
        return TEXT_ROLE
    return BORDER_ROLE


def planned(text: str, rel: str) -> list[tuple[int, int, str, str]]:
    """(line_no, col, literal, replacement) for every occurrence in code."""
    code = strip_comments(text)
    pinned = PINNED.get(rel, {})
    hits: list[tuple[int, int, str, str]] = []
    for literal in sorted(REPLACE, key=len, reverse=True):
        if literal in pinned:
            continue
        for m in re.finditer(re.escape(literal), code):
            line_start = code.rfind("\n", 0, m.start()) + 1
            line_end = code.find("\n", m.start())
            if line_end == -1:
                line_end = len(code)
            col = m.start() - line_start
            line = text[line_start:line_end]
            hits.append((code.count("\n", 0, m.start()) + 1, col, literal, role_for(line, col, literal)))
    return sorted(hits, key=lambda h: (h[0], h[1]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    todo: list[str] = []
    applied = 0
    files = sorted(list(SRC.rglob("*.tsx")) + list(SRC.rglob("*.ts")))
    for path in files:
        rel = str(path.relative_to(SRC))
        if "/test/" in f"/{rel}":
            continue
        original = path.read_text()
        edits = planned(original, rel)
        if not edits:
            continue
        if args.check:
            for line_no, _col, literal, replacement in edits:
                todo.append(f"{rel}:{line_no} {literal} -> {replacement}")
            continue
        pieces: list[str] = []
        cursor = 0
        for line_no, col, literal, replacement in edits:
            line_start = sum(len(l) + 1 for l in original.split("\n")[:line_no - 1])
            at = line_start + col
            pieces.append(original[cursor:at])
            pieces.append(replacement)
            cursor = at + len(literal)
        pieces.append(original[cursor:])
        new = "".join(pieces)
        # `var(--border, #334155)` — the token is declared, so the dead fallback goes
        new = new.replace("var(--border, " + BORDER_ROLE + ")", "var(--border)")
        if new != original:
            path.write_text(new)
            applied += len(edits)
            print(f"  {rel}: {len(edits)} site(s)")
            for line_no, _c, literal, replacement in edits:
                print(f"      :{line_no} {literal} -> {replacement}")

    for rel, literals in PINNED.items():
        text = (SRC / rel).read_text()
        for literal, why in literals.items():
            if literal not in text:
                todo.append(f"PIN {rel}: {literal} is gone — re-point the pin ({why})")

    if args.check:
        if todo:
            print(f"{len(todo)} theme literal(s) to fix:")
            for t in todo:
                print("   ", t)
            return 1
        print("no theme literals left outside the pinned set")
        return 0
    print(f"applied {applied} replacement(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
