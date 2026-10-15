#!/usr/bin/env python3
"""codemod_veil_pins.py — pin a chip's own-ink veil to a surface.

WHY THIS EXISTS
  F-120's sweep rewrote the status palette's literals and veils as
  `rgb(var(--role-rgb) / a)`. That is the right token and the wrong ground: a
  veil painted with `transparent` (or with nothing at all) shows whatever is
  behind it, so the chip's own ink sits on a ground whose lightness is the PAGE
  ground plus a*ink. On the page ground (`--bg`, #f4f2ee in light) that lands at
  4.08–4.34:1 — measured on /ml-ops, /audit, /teams, /elite, /ab-testing.

  F-121 already established the fix for the `color-mix` form: mix onto
  `var(--surface)`, so the chip's ground stops moving with the page. This
  codemod applies the same rule to the `rgb()` form, and caps the alpha at the
  largest value the role's own ink can survive on a surface.

  A veil that carries NO role ink in the same element is decorative (a glow, a
  border tint, a fill under a different colour) and is left alone — the rule is
  about a chip sitting on a veil of its own ink, not about tinted fills.

SCOPE
  --report   list what would change, write nothing
  (default)  rewrite in place
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
CSS = SRC / "index.css"

# Roles whose veil can sit under their own ink.
ROLE_INK = {
    "gain": "--gain",
    "loss": "--loss",
    "warn": "--warn",
    "accent": "--accent",
    "ai-model": "--ai-model",
    "info": "--info",
    "link": "--link",
}

# Files that import a CANVAS renderer cannot take a var() either way; the colour
# gate exempts them for the same reason and this codemod stays in step with it.
CANVAS = re.compile(r"lightweight-charts|chart\.js|echarts|from 'recharts'")
EXEMPT_PATH = re.compile(r"features/chart-bot/|\.test\.tsx?$")

FLOOR = 4.55  # AA for body text plus the same +0.05 margin the gate uses


COMMENT = re.compile(r"/\*[\s\S]*?\*/")


def light_palette(css: str) -> dict[str, str]:
    # Comments FIRST. This selector is mentioned in prose three times before the
    # rule that declares it (`index.css` explains the light block above itself), and
    # an index search on the raw text finds the mention and reads the NEXT block --
    # which is the AI surface's dark palette. That is how a cap for `--gain` came out
    # as 0.27 for a value whose real cap is 0.15 (F-110's trap, one layer up: the
    # rule was reading a block it was never pointed at).
    css = COMMENT.sub(" ", css)
    at = css.index(':root[data-theme="light"]')
    i = css.index("{", at)
    depth, j = 0, i
    while j < len(css):
        if css[j] == "{":
            depth += 1
        elif css[j] == "}":
            depth -= 1
            if not depth:
                break
        j += 1
    body = css[i + 1 : j]
    return dict(re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", body))


def lum(hex6: str) -> float:
    hex6 = hex6.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        c = int(hex6[i : i + 2], 16) / 255
        vals.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def ratio(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def tint(ink: str, alpha: float, ground: str) -> str:
    c = lambda h: [int(h.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)]  # noqa: E731
    a, b = c(ink), c(ground)
    return "#" + "".join(f"{round(a[i] * alpha + b[i] * (1 - alpha)):02x}" for i in range(3))


def cap_for(ink: str, ground: str) -> float:
    best = 0.0
    for step in range(1, 41):
        a = step / 100
        if ratio(ink, tint(ink, a, ground)) >= FLOOR:
            best = a
    return round(best, 2)


FILL_HINT = re.compile(r"(background|backgroundColor|bg)\s*[:=]")
BORDER_HINT = re.compile(r"border[A-Za-z]*\s*[:=]")


def is_fill(line: str, at: int) -> bool:
    """Is the veil at `at` painted as a background rather than a border?

    The head runs from the start of the line to the match, and the LAST hint wins:
    a ternary writes both (`background: a ? 'x' : 'y'`), and a 44-character
    lookbehind was short enough to lose the `border:` that introduced a border.
    """
    head = line[:at]
    border = BORDER_HINT.search(head)
    fill = FILL_HINT.search(head)
    if not border:
        return True
    return bool(fill) and fill.start() > border.start()


VEIL = re.compile(r"rgb\(var\(--([a-z-]+)-rgb\)\s*/\s*(\.?\d+(?:\.\d+)?)\)")


def carries_ink(window: str, role: str) -> bool:
    """Same predicate as the gate (status_palette_tokens.test.ts).

    The pinned-mix prefix is stripped first: `color-mix(in srgb, var(--gain) 13%,
    var(--surface))` is a GROUND, and matching `var(--gain)` inside it would report
    every pinned chip as its own failure. The ink is then a bare token or a
    `text-<role>` class, with a boundary so `--gain-rgb` (the veil) never counts.
    """
    ink_text = re.sub(r"color-mix\(in srgb,\s*", "", window)
    return bool(re.search(rf"text-{role}(?![a-z0-9-])", ink_text) or re.search(rf"--{role}(?![a-z0-9-])", ink_text))


def sources():
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in (".ts", ".tsx"):
            continue
        rel = path.relative_to(SRC).as_posix()
        if EXEMPT_PATH.search(rel):
            continue
        text = path.read_text(encoding="utf8")
        if CANVAS.search(text):
            continue
        yield path, rel, text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    pal = light_palette(CSS.read_text(encoding="utf8"))
    caps = {}
    for role, tok in ROLE_INK.items():
        ink = pal.get(tok)
        if ink:
            caps[role] = cap_for(ink, pal["--surface"])
    print("surface caps (alpha at which the role's own ink clears AA on --surface):")
    print("  " + "  ".join(f"{r}={c}" for r, c in sorted(caps.items())))

    changed_files, changed_sites, skipped = 0, 0, 0
    for path, rel, text in sources():
        lines = text.split("\n")
        out = list(lines)
        touched = 0
        for i, line in enumerate(lines):
            window = (lines[i - 1] if i else "") + "\n" + line + "\n" + (lines[i + 1] if i + 1 < len(lines) else "")
            if "rgb(var(--" not in line:
                continue

            def sub(m: re.Match) -> str:
                nonlocal skipped, touched
                role, raw = m.group(1), m.group(2)
                if role not in caps or not carries_ink(window, role):
                    skipped += 1
                    return m.group(0)
                # FILLS ONLY. The rule is about the ground the ink sits on; a border
                # is not behind the glyph, so capping one only washes out the chip's
                # outline (an earlier pass did that to 27 borders and they were put
                # back with restore_border_veils.py).
                if not is_fill(line, m.start()):
                    skipped += 1
                    return m.group(0)
                # RUF034: the ternary here had two identical arms — a recorded no-op, so the
                # value is unchanged. This instrument is frozen: its output landed and was
                # measured during the 2026-10 veil-pinning pass.
                alpha = float(raw)
                # Pin EVERY own-ink veil, not only the over-cap ones. A veil at 0.10
                # is legible on a card and under the floor on the page ground, and
                # which of the two is behind it is not a property of this line. Pinned,
                # the chip's ground is the same everywhere and the alpha is the only
                # variable left -- so the cap below is the whole rule.
                pct = round(min(alpha, caps[role]) * 100)
                # Tailwind arbitrary values cannot contain spaces: the underscore
                # form is what the class attribute needs, plain spaces elsewhere.
                if m.group(0) in line and ("class" in window or "bg-[" in window):
                    replacement = (
                        f"color-mix(in_srgb,var(--{role})_{pct}%,var(--surface))"
                        if "in_srgb" in m.group(0) or "bg-[rgb(" in window
                        else f"color-mix(in srgb, var(--{role}) {pct}%, var(--surface))"
                    )
                    # a class attribute needs the underscore form regardless
                    if "bg-[rgb(" in window:
                        replacement = f"color-mix(in_srgb,var(--{role})_{pct}%,var(--surface))"
                else:
                    replacement = f"color-mix(in srgb, var(--{role}) {pct}%, var(--surface))"
                touched += 1
                return replacement

            out[i] = VEIL.sub(sub, line)
        if touched:
            changed_files += 1
            changed_sites += touched
            print(f"  {rel}: {touched}")
            if not args.report:
                path.write_text("\n".join(out), encoding="utf8")
    print(
        f"\n{changed_sites} veils in {changed_files} files "
        f"({'would change' if args.report else 'changed'}); "
        f"{skipped} left alone (decorative, or already under the cap)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
