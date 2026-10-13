#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bound a second colour mechanism the existing ratchet cannot see.

`scripts/frontend_colour_ratchet.py` counts **hex literals** in component source
and refuses to let that number rise. The mechanism that produced finding F-43 is
not made of hex literals in components: it is Tailwind palette classes resolved
by the stock-palette remap in `frontend/tailwind.config.ts`, where `slate.100`
is pinned to `#e8e6e1` — a light grey with no `[data-theme]` variant. In the dark
theme that reads as near-white on near-black (15.3:1); in the light theme
(measured 2026-10-13, `audit-2026-10/colour/theme-legibility-before-light.json`)
the same class is **1.12:1** on `--bg` for page titles and headline money
figures, and 1.34–1.92:1 for the `200`/`300` steps.

So the colour ratchet's number can fall to zero while every page title in the
product is invisible in one of the two themes. This script counts that second
mechanism and puts it under the same rule as the first: **the number may only
fall**, per file, and a file that reaches zero is deleted from the baseline
rather than left at 0.

Scope, stated as a denominator: every `text-(slate|gray|zinc|neutral|stone)-
{50,100,200,300}` occurrence under `frontend/src/`, in `.tsx`, `.ts` and `.css`.
Those five ramps are the same fixed values in `tailwind.config.ts`, so a use of
any of them is a use of a colour that cannot follow `[data-theme]`. The three
lighter steps (`50/100/200/300`) are the ones that flip from "near-white on
near-black" to "near-white on near-white"; the `400`–`950` steps are legible on
the light ground and are not counted here.

    python scripts/frontend_light_palette_ratchet.py            # report
    python scripts/frontend_light_palette_ratchet.py --check    # gate (exit 1 on a rise)
    python scripts/frontend_light_palette_ratchet.py --update   # rewrite the baseline

The replacement itself is per call site and needs a design decision (which role —
`text-strong`, `text-ink`, `text-dim` — each element is playing), which is why
WP-06(b) is a ratchet and not a codemod: `scripts/frontend_token_codemod.py`
exists for the substitutions whose *dark* value is byte-identical, and these are
not that. The ten sites WP-06(a) converted were classified one at a time.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "frontend" / "src"
BASELINE = REPO / "docs" / "FRONTEND_LIGHT_PALETTE_DEBT.json"

STEPS = ("50", "100", "200", "300")
RAMPS = ("slate", "gray", "zinc", "neutral", "stone")
PATTERN = re.compile(rf"\btext-(?:{'|'.join(RAMPS)})-(?:{'|'.join(STEPS)})(?!\d)")
SUFFIXES = (".tsx", ".ts", ".css")


def _iter_sources():
    """Shipped frontend source. Test files are excluded: a test that asserts which
    class a component carries has to name the class, and counting its own fixture
    would make the ratchet about the test suite rather than about the product."""
    if not SRC.exists():
        raise SystemExit(f"frontend source not found at {SRC}")
    for path in sorted(SRC.rglob("*")):
        if not path.is_file() or path.suffix not in SUFFIXES:
            continue
        if "test" in path.parts or ".test." in path.name or ".spec." in path.name:
            continue
        yield path


def count_current() -> dict[str, int]:
    """Occurrences per file, repo-relative, files with zero omitted."""
    counts: dict[str, int] = {}
    for path in _iter_sources():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:  # pragma: no cover — a binary under src/
            continue
        n = len(PATTERN.findall(text))
        if n:
            counts[str(path.relative_to(REPO))] = n
    return counts


def load_baseline() -> dict:
    if not BASELINE.exists():
        return {"_total": 0, "files": {}}
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def write_baseline(counts: dict[str, int]) -> None:
    payload = {
        "_doc": (
            "Text uses of the fixed palette classes text-{slate,gray,zinc,neutral,stone}-{50,100,200,300} "
            "under frontend/src/. These resolve through the stock-palette remap in frontend/tailwind.config.ts "
            "to literal hexes with no [data-theme] variant, so in the light theme they render light-on-light "
            "(measured: 1.12:1 for page titles, audit-2026-10/colour/theme-legibility-before-light.json). "
            "The number may only fall. Regenerate with: python scripts/frontend_light_palette_ratchet.py --update. "
            "A file that reaches zero is removed from this list."
        ),
        "_total": sum(counts.values()),
        "_files": len(counts),
        "files": dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
    }
    BASELINE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if the count rose anywhere")
    ap.add_argument("--update", action="store_true", help="rewrite the baseline from the current tree")
    ap.add_argument("--quiet", action="store_true", help="only print the totals")
    args = ap.parse_args(argv)

    current = count_current()
    baseline = load_baseline()
    base_files: dict[str, int] = baseline.get("files", {})
    base_total = int(baseline.get("_total", sum(base_files.values())))

    if args.update:
        write_baseline(current)
        print(f"baseline written: {BASELINE.relative_to(REPO)}")
        print(f"  total {base_total} -> {sum(current.values())}")
        print(f"  files {len(base_files)} -> {len(current)}")
        return 0

    total = sum(current.values())
    rises: list[str] = []
    for path, n in sorted(current.items()):
        allowed = base_files.get(path, 0)
        if n > allowed:
            rises.append(f"{path}: {allowed} -> {n}")
            if not args.quiet:
                print(f"  RISE {path}: {allowed} -> {n}")
    gone = [p for p in base_files if p not in current]

    print(f"light-palette text uses: {total} in {len(current)} files (baseline {base_total} in {len(base_files)})")
    if gone and not args.quiet:
        for p in sorted(gone):
            print(f"  cleared {p} (baseline {base_files[p]} -> 0) — remove it with --update")

    if args.check:
        if rises:
            print("\nFAIL: the fixed palette grew. These classes cannot follow [data-theme];")
            print("use the semantic scale instead (text-strong / text-ink / text-dim / text-muted / text-faint).")
            for r in rises:
                print(f"  {r}")
            return 1
        if total > base_total:
            print(f"\nFAIL: total rose {base_total} -> {total}")
            return 1
        print("OK: no file rose and the total did not rise.")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
