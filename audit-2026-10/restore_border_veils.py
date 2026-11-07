#!/usr/bin/env python3
"""Restore the alpha of veils that are NOT the ground under an ink.

`codemod_veil_pins.py` pinned every `rgb(var(--role-rgb) / a)` in an element that
also carried the role's ink — fill AND border. The fill is the ground the text
sits on, so capping it is the fix; a BORDER is not behind the ink at all, so
capping it only washed out the chip's outline (WCAG 1.4.11 asks 3:1 of a border
that carries meaning, and these are decorative rings around a filled chip).

This script puts the borders back, using HEAD as the source of truth for each
original alpha, and leaves the fills pinned. It pairs the two versions line by
line, so a file that has other uncommitted work in it is untouched outside the
single expression it restores.
"""

from __future__ import annotations

import difflib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

PINNED = re.compile(r"color-mix\(in (?:srgb|_srgb),\s*var\(--([a-z-]+)\)[ _](\d+)%,\s*var\(--surface\)\)")
ORIG = re.compile(r"rgb\(var\(--([a-z-]+)-rgb\)\s*/\s*(\.?\d+(?:\.\d+)?)\)")

BORDER_HINT = re.compile(r"border[A-Za-z]*\s*[:=]")


def is_border(text: str, at: int) -> bool:
    """Is the veil at `at` in a border position rather than a fill?"""
    head = text[max(0, at - 40) : at]
    return bool(BORDER_HINT.search(head)) and not re.search(r"(background|backgroundColor|bg)\s*[:=]\s*$", head)


def main() -> int:
    report = "--report" in sys.argv
    changed_files = changed = 0
    for cur in sorted(SRC.rglob("*.tsx")) + sorted(SRC.rglob("*.ts")):
        rel = cur.relative_to(ROOT).as_posix()
        head = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=ROOT, capture_output=True, text=True, check=False)
        if head.returncode:
            continue
        old_lines = head.stdout.split("\n")
        new_lines = cur.read_text(encoding="utf8").split("\n")
        sm = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
        touched = 0
        out = list(new_lines)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag != "replace" or (i2 - i1) != (j2 - j1):
                continue
            for k in range(i2 - i1):
                o_line, n_line = old_lines[i1 + k], new_lines[j1 + k]
                hits = [m for m in PINNED.finditer(n_line) if is_border(n_line, m.start())]
                if not hits:
                    continue
                origs = [m for m in ORIG.finditer(o_line)]
                rebuilt = []
                for m in hits:
                    role, _pct = m.group(1), int(m.group(2))
                    # match the same role on the HEAD line; else keep it pinned
                    cand = next((o for o in origs if o.group(1) == role), None)
                    if cand is None:
                        continue
                    origs.remove(cand)
                    rebuilt.append(
                        (
                            m.start(),
                            m.end(),
                            f"rgb(var(--{role}-rgb) / {cand.group(2).lstrip('0') or '0'})".replace(" / .", " / 0."),
                        )
                    )
                for start, end, text in reversed(rebuilt):
                    n_line = n_line[:start] + text + n_line[end:]
                if n_line != new_lines[j1 + k]:
                    out[j1 + k] = n_line
                    touched += 1
        if touched:
            changed_files += 1
            changed += touched
            print(f"  {rel}: {touched} border(s) restored")
            if not report:
                cur.write_text("\n".join(out), encoding="utf8")
    print(f"\n{changed} borders in {changed_files} files ({'would restore' if report else 'restored'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
