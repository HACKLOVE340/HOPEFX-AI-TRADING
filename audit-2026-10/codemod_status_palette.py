# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Map the Tailwind-500 status palette onto the role tokens (F-103, the last class).

    python audit-2026-10/codemod_status_palette.py --report   # what would change
    python audit-2026-10/codemod_status_palette.py            # apply

## Why these are defects and not just untidy

`#22c55e`, `#ef4444`, `#f59e0b` and friends are the dark-theme aesthetic: they are
bright enough to read on a near-black ground and much too light to read on paper.
Measured on the light theme's own wells, `#ef4444` is 3.76:1 on `#ffffff` and
`#22c55e` is 2.28:1 — the same reason the light theme's `--gain` is `#147745` and
not `#22c55e`. A literal here does not follow either theme, so a fix is the role
token, not a different literal.

## What is deliberately excluded

- `features/chart-bot/**` and `features/**/design-tokens.ts`: the chart-bot's dark
  instrument palette. It is a decision (see the `[data-surface="ai"]` scope), its
  grounds and inks are a matched literal set, and half its "colours" are values
  handed to a canvas renderer rather than CSS the theme paints.
- anything under `src/test/` (fixtures assert on literal shapes on purpose).
- a file that references no theme token at all: that is a palette file, and
  rewriting it would change the palette rather than repair a theme violation.
  This is the same file-level rule the ground gate uses.

Alpha veils (`rgba(239,68,68,0.12)`) become `rgb(var(--loss-rgb) / 0.12)` -- the
same veil, now following the theme. A veil that carries text and is too dark for
it is a separate, per-site judgement: those are found by measurement (the render
pass), not by this sweep, and are fixed with a surface-based `color-mix`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parent.parent
SRC: Final = REPO / "frontend" / "src"

EXCLUDE_PARTS: Final = ("chart-bot", "design-tokens.ts", "test")

#: A canvas renderer cannot parse `var(--x)`: the value is not CSS the page
#: paints, it is a string handed to a drawing library. Those files are listed and
#: left alone -- each site is a judgement about the canvas, not a theme fix.
CANVAS_RENDERER: Final = re.compile(r"lightweight-charts|chart\.js|react-chartjs|echarts")

#: `rgba(r,g,b,a)` veil -> role triplet with the same alpha.
VEILS: Final[dict[str, str]] = {
    "239,68,68": "loss",
    "220,38,38": "loss",
    "34,197,94": "gain",
    "16,185,129": "gain",
    "22,163,74": "gain",
    "245,158,11": "warn",
    "249,115,22": "warn",
    "234,179,8": "warn",
    "59,130,246": "info",
    "37,99,235": "info",
    "14,165,233": "info",
    "139,92,246": "ai-model",
    "167,139,250": "ai-model",
    "192,132,252": "ai-model",
}

#: status ink -> role token. Values are the DARK theme's bright forms; the token
#: resolves to whatever each theme needs.
INKS: Final[dict[str, str]] = {
    "22c55e": "gain",
    "16a34a": "gain",
    "10b981": "gain",
    "4ade80": "gain",
    "ef4444": "loss",
    "dc2626": "loss",
    "f43f5e": "loss",
    "f87171": "loss",
    "f59e0b": "warn",
    "eab308": "warn",
    "fbbf24": "warn",
    "facc15": "warn",
    "f97316": "degraded",
    "fb923c": "degraded",
    "94a3b8": "text-muted",
    "64748b": "text-muted",
    "9ca3af": "text-muted",
    "3b82f6": "info",
    "2563eb": "info",
    "8b5cf6": "ai-model",
    "a78bfa": "ai-model",
}

THEME_TOKEN: Final = re.compile(r"var\(--[\w-]+\)")

#: The 8-digit form (`#22c55e20` = a 12.5% veil). Both earlier sweeps skipped it
#: on purpose -- a pattern like `#22c55e` must not half-match it -- which left 69
#: of them in the tree. They are the same defect one layer down: a veil that
#: cannot follow the theme. `#26a17b` (USDT) is a brand mark and stays.
ALPHA8: Final[dict[str, str]] = {
    "22c55e": "gain",
    "16a34a": "gain",
    "10b981": "gain",
    "4ade80": "gain",
    "00e676": "gain",
    "00ff88": "gain",
    "00c853": "gain",
    "2fbf71": "gain",
    "ef4444": "loss",
    "dc2626": "loss",
    "f43f5e": "loss",
    "f87171": "loss",
    "ff1744": "loss",
    "ff3b5c": "loss",
    "e11d48": "loss",
    "f54966": "loss",
    "f59e0b": "warn",
    "eab308": "warn",
    "fbbf24": "warn",
    "facc15": "warn",
    "ffab00": "warn",
    "d97706": "warn",
    "f97316": "degraded",
    "fb923c": "degraded",
    "3b82f6": "info",
    "2563eb": "info",
    "00d4ff": "info",
    "0ea5e9": "info",
    "38bdf8": "info",
    "1063d0": "info",
    "7dd3fc": "info",
    "8b5cf6": "ai-model",
    "a78bfa": "ai-model",
    "7c3aed": "ai-model",
    "6366f1": "ai-model",
    # neutral veils: --border-strong-rgb is declared in every scope, so these
    # follow the theme instead of staying slate
    "64748b": "border-strong",
    "94a3b8": "border-strong",
    "334155": "border-strong",
    "1e293b": "border-strong",
    "475569": "border-strong",
    "0f172a": "border-strong",
}


def eligible(path: Path) -> bool:
    rel = path.as_posix()
    if any(part in rel for part in EXCLUDE_PARTS):
        return False
    text = path.read_text()
    if CANVAS_RENDERER.search(text):
        return False
    return bool(THEME_TOKEN.search(text))


def rewrite(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}

    def veil(m: re.Match[str]) -> str:
        key_rgb = f"{m.group(1)},{m.group(2)},{m.group(3)}"
        role = VEILS.get(key_rgb)
        if role is None:
            return m.group(0)
        key = f"rgba({key_rgb}, {m.group(4)})"
        counts[key] = counts.get(key, 0) + 1
        return f"rgb(var(--{role}-rgb) / {m.group(4)})"

    text = re.sub(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9.]+)\s*\)", veil, text)

    # 8-digit first: the 6-digit pass must not see half of it
    def alpha8(m: re.Match[str]) -> str:
        base = m.group(1).lower()
        role = ALPHA8.get(base)
        if role is None:
            return m.group(0)
        a = round(int(m.group(2), 16) / 255, 2)
        counts[f"#{base}{m.group(2)}"] = counts.get(f"#{base}{m.group(2)}", 0) + 1
        return f"rgb(var(--{role}-rgb) / {a})"

    text = re.sub(r"#([0-9a-fA-F]{6})([0-9a-fA-F]{2})(?![0-9a-fA-F])", alpha8, text)

    for literal, role in INKS.items():
        # a complete literal only: `#22c55e22` (alpha suffix) is not this value
        pattern = re.compile(rf"#{literal}(?![\da-fA-F])", re.I)
        n = len(pattern.findall(text))
        if n:
            counts[f"#{literal}"] = counts.get(f"#{literal}", 0) + n
            text = pattern.sub(f"var(--{role})", text)
    return text, counts


def targets() -> list[Path]:
    return [p for p in sorted(SRC.rglob("*.ts*")) if p.suffix in (".ts", ".tsx") and p.parts[-2] != "test"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true", help="print, change nothing")
    args = ap.parse_args()

    grand: dict[str, int] = {}
    files = 0
    for path in targets():
        if not eligible(path):
            continue
        new, counts = rewrite(path.read_text())
        if not counts:
            continue
        files += 1
        for k, n in counts.items():
            grand[k] = grand.get(k, 0) + n
        print(f"  {path.relative_to(SRC)}: " + ", ".join(f"{n} x {k}" for k, n in sorted(counts.items())))
        if not args.report:
            path.write_text(new)
    skipped = [
        p.relative_to(SRC)
        for p in targets()
        if p.suffix in (".ts", ".tsx")
        and CANVAS_RENDERER.search(p.read_text())
        and not any(x in p.as_posix() for x in EXCLUDE_PARTS)
    ]
    if skipped:
        print("\ncanvas-renderer files, left alone (a var() there paints nothing):")
        for s_ in skipped:
            print(f"  {s_}")
    total = sum(grand.values())
    print(f"\n{total} literals across {files} files" + (" (report only)" if args.report else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
