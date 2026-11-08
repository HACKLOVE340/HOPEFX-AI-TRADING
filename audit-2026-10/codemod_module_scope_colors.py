# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Replace eagerly-resolved colours in module-scope style maps with `var()`.

    python audit-2026-10/codemod_module_scope_colors.py            # apply
    python audit-2026-10/codemod_module_scope_colors.py --check    # exit 1 if any remain

## The defect this removes

A module-scope style map is built **once**, while the bundle is evaluating:

    const s: React.CSSProperties = { label: { color: tokenColor('--text-dim') } };

`tokenColor()` resolves to a concrete colour string. Whatever palette is live at
that instant is therefore frozen into the object for the life of the document:

  * on a light-theme load the attribute may not exist yet, so the map is built
    against the dark default (index.html now applies the theme pre-bundle, which
    closes the first-load half of this);
  * and after an in-app theme toggle the map is never rebuilt at all, so the
    previous palette's ink and ground stay on screen until a reload.

`var(--token)` has neither problem: the browser re-resolves it on every paint,
so the declaration follows the theme with no rebuild. CSS consumer only — these
are `CSSProperties` maps by construction, which is the check that keeps a
charting-library colour (a value handed to a canvas renderer, which cannot parse
`var()`) out of this rewrite.

The gate that keeps it fixed is `frontend/src/test/module_scope_colors.test.ts`
(and it was proven to fail by deleting one rewrite's `var()` back to a call).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parent.parent
SRC: Final = REPO / "frontend" / "src"

#: `const s: React.CSSProperties = {` / `export const pg: Record<string, CSSProperties> = {`
#: `const s: React.CSSProperties = {` / `const pg: Record<string, React.CSSProperties> = {`
OPEN_RE: Final = re.compile(r"^(export\s+)?const\s+(\w+)\s*:\s*[^=]*CSSProperties[^=]*=\s*\{")
CALL_RE: Final = re.compile(r"tokenColor\(\s*'(--[a-z0-9-]+)'\s*(?:,\s*('[^']*')\s*)?\)")


def rewritten(line: str) -> tuple[str, int]:
    """Rewrite calls on one line; the quote style follows the context."""
    out, pos, n = "", 0, 0
    while True:
        m = CALL_RE.search(line, pos)
        if not m:
            out += line[pos:]
            break
        out += line[pos : m.start()]
        token, fallback = m.group(1), m.group(2)
        inner = f"var({token}{', ' + fallback if fallback else ''})"
        # Inside a template literal the substitution must stay bare; in an object
        # literal the style value is a string.
        if line.count("`", 0, m.start()) % 2 == 1:
            out += inner
        else:
            out += f"'{inner}'"
        pos = m.end()
        n += 1
    return out, n


def scan(text: str) -> list[tuple[int, str, str]]:
    """(line number, before, after) for each style-map line that needs it."""
    lines, ranges, start = text.splitlines(), [], None
    for i, line in enumerate(lines):
        if start is None and OPEN_RE.match(line):
            start = i
            continue
        if start is not None and re.match(r"^\};?\s*$", line):
            ranges.append((start, i))
            start = None
    found = []
    for lo, hi in ranges:
        for i in range(lo, hi + 1):
            if "tokenColor(" in lines[i]:
                after, n = rewritten(lines[i])
                if n:
                    found.append((i + 1, lines[i], after))
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if any remain")
    args = ap.parse_args()

    files = sorted([*SRC.rglob("*.tsx"), *SRC.rglob("*.ts")])
    total, touched = 0, []
    for path in files:
        text = path.read_text()
        hits = scan(text)
        if not hits:
            continue
        total += len(hits)
        if args.check:
            for line_no, before, _ in hits[:3]:
                print(f"  {path.relative_to(REPO)}:{line_no}: {before.strip()[:96]}")
            continue
        lines = text.splitlines()
        for line_no, _, after in hits:
            lines[line_no - 1] = after
        path.write_text("\n".join(lines) + ("\n" if text.endswith("\n") else ""))
        touched.append((str(path.relative_to(REPO)), len(hits)))

    if args.check:
        print(
            f"\n{total} eagerly-resolved colours in module-scope style maps"
            if total
            else "\n0 eagerly-resolved colours in module-scope style maps"
        )
        return 1 if total else 0
    for rel, n in touched:
        print(f"  {rel}: {n}")
    print(f"\n{total} call(s) in {len(touched)} file(s) now use var()")
    return 0


if __name__ == "__main__":
    sys.exit(main())
