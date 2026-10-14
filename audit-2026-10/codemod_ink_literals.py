#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Re-point theme-blind ink literals at the tokens that mean the same thing.

## Why

`frontend/src/index.css` declares a palette per theme, and a literal cannot
answer to it. An ink literal is therefore a colour that is right in exactly one
theme, and the light theme is the one that pays: `#4ade80` measures 1.74:1 on
`#ffffff`, `#f59e0b` 1.79:1 on the light well — both are well-chosen in the dark
theme, which is why they survived. This is the same defect as F-38 (tokens that
were right in one theme) and F-103 (surfaces that were), one layer further out:
the call site.

The ratchet (`scripts/frontend_colour_ratchet.py`) records how many literals the
tree has and refuses to let the number grow. It deliberately says nothing about
whether each one is legible, because the codemod that would have to follow it
"is the owner's call". This is that codemod, scoped to the position where the
defect is real.

## What it rewrites

**Ink positions only.** A key whose value is a text colour — `color`, `fg`,
`ink`, `textColor`, `foreground`, and Tailwind's `text-[#…]` — plus the two
positions where an ink sits on a fill this file also rewrites:

  * a chip that paints a LITERAL fill and a LITERAL ink (or an `rgba()` tint of
    one): the fill becomes `var(--raised)`, the ink becomes the hue token, the
    border becomes the hue. This is F-105's rule, applied to the literal form of
    the same chip — a dark green fill with bright green text is unreadable in
    the light theme for the same reason a token fill with token ink was.
  * an ink that sits on a SOLID hue fill (`--loss`, `--gain`, `--warn`,
    `--accent`): it becomes that fill's on-colour, which flips with the theme.

Fills, borders, chart series colours and every `upColor`/`wickColor` are left
alone: a fill that is wrong in one theme is F-103's separate ledger, and
rewriting it here would change the meaning of a chart rather than the legibility
of a word. A literal inside a canvas-chart option object — where `var()` cannot
resolve, because the value is read by JavaScript and painted into a bitmap — is
reported and skipped rather than rewritten into a silent no-op.

## The mapping is by role, not by distance

`#f1f5f9` and `#060d18` are both near-greys; one is the primary ink in the dark
theme and the other is a chart ground. Distance in RGB cannot tell them apart and
would map the near-black panel fill onto `--text`. So the table below is
explicit and named by purpose, and the two decisions it encodes are:

  * a desaturated colour is text, and its LIGHTNESS chooses the rung of the ramp
    (`--text` → `--text-muted` → `--text-faint`);
  * a saturated colour is a semantic hue, and its HUE chooses the token.

Run with `--check` to list sites without writing, `--apply` to write, `--json`
to emit the full per-site report. Re-runnable: a site already on a token is not
a literal and is not matched.
"""

from __future__ import annotations

import argparse
import colorsys
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

HEX = r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})"

#: Keys whose value is painted as text.
INK_KEYS = ("color", "fg", "ink", "textColor", "foreground", "text")
#: Keys whose value is painted as a ground. Only used to decide whether an ink
#: sits on a literal chip; never rewritten on its own.
BG_KEYS = ("background", "backgroundColor", "bg")
#: A chip's edge. Rewritten only when the chip's fill is rewritten.
BORDER_KEYS = ("border", "borderColor")
#: Canvas-chart option keys. `var()` cannot resolve in these: the value is read
#: by JavaScript, so the rewrite must go through `tokenColor()` or not at all.
CANVAS_KEYS = (
    "upColor", "downColor", "borderUpColor", "borderDownColor",
    "wickUpColor", "wickDownColor", "textColor", "vertLines", "horzLines",
    "lineColor", "topColor", "bottomColor", "crosshairColor",
)

#: Brand colours. Not palette debt — a Bitcoin logo is orange in both themes,
#: and re-pointing it at `--warn` would say the logo means "warning".
BRAND = {"#f7931a", "#627eea", "#26a17b", "#2775ca", "#8247e5", "#e6007a"}

#: The values that are already theme-aware, so a rewrite would be a no-op.
TOKENISED = re.compile(r"var\(--")


def rgb(hexstr: str) -> tuple[float, float, float]:
    h = hexstr.lstrip("#")[:6]
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def role(hexstr: str) -> str | None:
    """The token this literal was standing in for, by purpose.

    Returns None for a brand colour, which is not a role (a Bitcoin logo is
    orange in both themes, and re-pointing it at `--warn` would say the logo
    means "warning").

    The two decisions encoded here, both of which distance in RGB gets wrong:

      * a DESATURATED colour is text, and the rung of the ramp is the lightness
        the author chose. `#94a3b8` sits at 0.20 saturation — close enough to
        grey that a hue band would file it as blue and hand a muted label the
        link colour;
      * a SATURATED colour is a semantic hue, and its HUE chooses the token.
        There is no blue in the palette, which is why six sites reach for one;
        `--info` was added rather than quietly repainting them gold.
    """
    low = hexstr.lower()
    if low in BRAND:
        return None
    r, g, b = rgb(low)
    h, l, _ = colorsys.rgb_to_hls(r, g, b)
    hue = h * 360
    # CHROMA, not HLS saturation. HLS saturation divides by the distance from
    # white, so a colour that is one step off white -- `#c9dcfb`, `#e7edf7`,
    # `#dceaff`, all four of which are light text in the AI workspaces -- reports
    # 0.86 and gets filed as a saturated blue. Chroma is the plain question:
    # how far apart are the channels.
    chroma = (max(r, g, b) - min(r, g, b))
    if chroma < 0.20:
        if l >= 0.80:
            return "--text"
        if l >= 0.42:
            return "--text-muted"
        return "--text-faint"
    if 80 <= hue < 175:
        return "--gain"
    if 175 <= hue < 250:
        return "--info"
    if 250 <= hue < 300:
        return "--ai-model"
    if 300 <= hue < 345:
        return "--accent"
    if hue >= 345 or hue < 20:
        return "--loss"
    return "--warn"  # 20-80: amber through orange


def is_near_black(hexstr: str) -> bool:
    """`#000` on a bright badge is not a text-ramp decision.

    A near-black ink is dark because the fill under it is BRIGHT — a severity
    badge painted from the status it is reporting. The ramp token that would
    replace it is dark in one theme and light in the other, and neither is right
    on both: only the fill's own on-colour is. Those sites are reported for a
    hand edit rather than rewritten into a different kind of wrong.
    """
    r, g, b = rgb(hexstr)
    _, l, _ = colorsys.rgb_to_hls(r, g, b)
    return l < 0.12



#: A hue's on-colour, for an ink that sits on a SOLID semantic fill. These are
#: the only inks that flip with the theme in the opposite direction from the
#: rest of the ramp, because the fill they sit on is bright in one theme and
#: dark in the other.
ON_FILL = {
    "--loss": "--on-danger", "--failed": "--on-danger", "--bear": "--on-danger",
    "--gain": "--on-gain", "--ok": "--on-gain", "--bull": "--on-gain",
    "--warn": "--on-warn", "--degraded": "--on-warn",
    "--accent": "--accent-ink",
    # NOT `--accent-soft`. A translucent tint is not a solid fill: what is under
    # it decides the ratio, and F-105 measured `--link` as the one ink that
    # clears the floor on it. The first version of this table treated the tint
    # as a fill and put `--accent-ink` (white in the light theme) on it — 1.16:1
    # on /superadmin and 1.29:1 on /observability, caught by the next pass.
    "--link": "--accent-ink", "--focus": "--accent-ink", "--ai-model": "--accent-ink",
}


def on_fill_for(body: str) -> str | None:
    """The on-colour of a solid semantic fill this object paints, if any."""
    m = re.search(r"\b(?:background|backgroundColor|bg)\s*:\s*['\"]var\((--[a-z-]+)\)['\"]", body)
    if not m:
        return None
    return ON_FILL.get(m.group(1))


def edge_role(hexstr: str) -> str:
    """A chip's edge: the hue when it has one, the hairline when it does not."""
    tok = role(hexstr)
    if tok in (None, "--text", "--text-muted", "--text-faint"):
        return "--border"
    return tok


def nearest_key(text: str, at: int) -> str | None:
    """The object key this literal is the value of, if the shape is `key: '…'`."""
    back = text[max(0, at - 60) : at]
    m = re.search(r"([A-Za-z_][\w]*)\s*:\s*['\"]?$", back)
    return m.group(1) if m else None


def in_canvas_context(text: str, at: int) -> bool:
    """True when the enclosing object is a chart's options rather than a DOM style."""
    back = text[max(0, at - 400) : at]
    return bool(re.search(r"\b(layout|options|chartOptions|chart|axis|axisOptions|priceScale|timeScale|crosshair|series)\s*:", back))


def style_objects(text: str):
    """Yield (start, end, body) for balanced `{ … }` runs, innermost first."""
    stack = []
    for i, ch in enumerate(text):
        if ch == "{":
            stack.append(i)
        elif ch == "}" and stack:
            start = stack.pop()
            yield start, i, text[start + 1 : i]


def classify_object(body: str) -> tuple[bool, bool]:
    """Does this object paint a ground, and an ink, with literals?"""
    has_bg = any(re.search(rf"\b{k}\s*:\s*['\"]?(?:{HEX}|rgba?)", body) for k in BG_KEYS)
    has_ink = any(re.search(rf"\b{k}\s*:\s*['\"]?{HEX}", body) for k in INK_KEYS)
    return has_bg, has_ink


def plan() -> list[dict]:
    edits: list[dict] = []
    seen: set[tuple[str, int, str]] = set()
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in (".tsx", ".ts", ".jsx", ".js"):
            continue
        if "/test/" in path.as_posix() or path.name.endswith(".test.ts"):
            continue
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")

        # Chips first: a literal fill and a literal ink in one object. The fill
        # is what makes the pair unreadable in one theme, so the pair moves
        # together — rewriting only its ink would lower the ratio, not lift it.
        chip_spans: set[tuple[int, int]] = set()
        kept: list[tuple[int, int]] = []
        # Innermost first: an outer object that contains a chip also contains the
        # chip's fill and ink, so without this every chip is planned twice and
        # the second plan lands on text the first one already rewrote.
        for start, end, body in sorted(style_objects(text), key=lambda t: t[1] - t[0]):
            if any(lo <= start and end <= hi for lo, hi in kept):
                continue
            if len(body) > 900:
                continue  # a page-level style object, not a chip
            has_bg, has_ink = classify_object(body)
            if not (has_bg and has_ink):
                continue
            # A fill that is already a token needs no rewrite, and the ink on it
            # is handled by the on-fill rule wherever it applies.
            if on_fill_for(body) and re.search(rf"\b({'|'.join(BG_KEYS)})\s*:\s*['\"]var\(", body):
                pass
            ink = re.search(rf"\b({'|'.join(INK_KEYS)})\s*:\s*['\"]({HEX})['\"]", body)
            if not ink:
                continue
            # An ink on a solid fill is a different question from an ink on a
            # tint: the fill is bright in one theme and dark in the other, so
            # the ink has to flip with it rather than follow the ramp.
            on_fill = on_fill_for(body)
            if on_fill is None and is_near_black(ink.group(2)):
                edits.append({"file": rel, "kind": "manual-dark-ink", "at": start + 1 + ink.start(2),
                              "before": ink.group(2), "after": "on-colour of its dynamic fill",
                              "line": text[:start + 1 + ink.start(2)].count("\n") + 1})
                continue
            tok = on_fill or role(ink.group(2))
            if tok is None:
                continue
            # `--raised` for the ground, the hue for the ink and the edge: the
            # rule F-105 landed after measuring the tinted alternative.
            abs_ink = start + 1 + ink.start(2)
            edits.append({
                "file": rel, "kind": "chip-ink", "at": abs_ink,
                "before": ink.group(2), "after": f"var({tok})",
                "line": text[:abs_ink].count("\n") + 1,
            })
            bg = re.search(rf"\b({'|'.join(BG_KEYS)})\s*:\s*['\"]?(?:{HEX}|rgba?\([^)]*\))", body)
            if bg:
                abs_bg = start + 1 + bg.end() - 1
                m_hex = re.search(HEX, bg.group(0) or "") or None
                lit = re.search(rf"\b({'|'.join(BG_KEYS)})\s*:\s*['\"]({HEX})['\"]", body)
                if lit:
                    at = start + 1 + lit.start(2)
                    edits.append({
                        "file": rel, "kind": "chip-fill", "at": at,
                        "before": lit.group(2), "after": "var(--raised)",
                        "line": text[:at].count("\n") + 1,
                    })
                else:
                    # An `rgba()` tint of the same hue — the tint form. Keep the
                    # alpha vocabulary by tinting `--raised` itself, which is a
                    # hex, so the rgba() the author wrote cannot survive: the
                    # ground becomes the raised panel and the ink carries the hue.
                    m_rgba = re.search(r"rgba?\([^)]*\)", bg.group(0))
                    if m_rgba:
                        at = start + 1 + bg.start() + m_rgba.start()
                        edits.append({
                            "file": rel, "kind": "chip-fill-rgba", "at": at,
                            "before": m_rgba.group(0), "after": "var(--raised)",
                            "line": text[:at].count("\n") + 1,
                        })
            # The edge follows the chip's INK, not its own hue: `#2c4c7a` is the
            # navy border of a navy panel, and reading it as a saturated blue
            # would repaint every AI panel's hairline `--info` while its text
            # stayed neutral.
            edge = edge_role(ink.group(2))
            for key in BORDER_KEYS:
                bd = re.search(rf"\b{key}\s*:\s*['\"]?(?:1px solid )?({HEX})", body)
                if bd and role(bd.group(1)) is not None:
                    at = start + 1 + bd.start(1)
                    edits.append({
                        "file": rel, "kind": "chip-edge", "at": at,
                        "before": bd.group(1), "after": f"var({edge})",
                        "line": text[:at].count("\n") + 1,
                    })
            chip_spans.add((start, end))
            kept.append((start, end))

        # An ink on a SOLID semantic fill, whatever the ink is written as. The
        # chip pass above only fires when BOTH halves are literals; this one
        # fires when the fill is a token and the ink is a token that is wrong on
        # it — `background: 'var(--link)', color: 'var(--text)'`, a gold button
        # wearing the page's ink: 2.53:1 in the light theme, on /sub-accounts'
        # "+ Sub-Account".
        for start, end, body in style_objects(text):
            if len(body) > 600:
                continue
            on_fill = on_fill_for(body)
            if not on_fill:
                continue
            ink = re.search(rf"\b({'|'.join(INK_KEYS)})\s*:\s*['\"](var\(--[a-z-]+\)|{HEX})['\"]", body)
            if not ink or ink.group(2) == f"var({on_fill})":
                continue
            at = start + 1 + ink.start(2)
            edits.append({"file": rel, "kind": "on-fill-ink", "at": at,
                          "before": ink.group(2), "after": f"var({on_fill})",
                          "line": text[:at].count("\n") + 1})

        # Then every bare ink literal, inside or outside a style object.
        covered = set()
        for e in edits:
            if e["file"] == rel:
                covered.add(e["at"])
        for m in re.finditer(rf"(?:^|[\s,{{(\[])([A-Za-z_][\w]*)\s*:\s*['\"]({HEX})['\"]", text):
            key, lit = m.group(1), m.group(2)
            at = m.start(2)
            if at in covered or key not in INK_KEYS:
                continue
            tok = role(lit)
            if tok is None:
                continue
            if is_near_black(lit):
                edits.append({"file": rel, "kind": "manual-dark-ink", "at": at,
                              "before": lit, "after": "on-colour of its dynamic fill",
                              "line": text[:at].count("\n") + 1})
                continue
            if key in CANVAS_KEYS or in_canvas_context(text, at):
                edits.append({"file": rel, "kind": "canvas-skip", "at": at, "before": lit,
                              "after": f"tokenColor('{tok}')", "line": text[:at].count("\n") + 1})
                continue
            edits.append({"file": rel, "kind": "ink", "at": at, "before": lit,
                          "after": f"var({tok})", "line": text[:at].count("\n") + 1})
        for m in re.finditer(rf"text-\[({HEX})\]", text):
            lit = m.group(1)
            tok = role(lit)
            if tok is None:
                continue
            at = m.start(1)
            edits.append({"file": rel, "kind": "ink-class", "at": at, "before": lit,
                          "after": f"var({tok})", "line": text[:at].count("\n") + 1})
    # One rewrite per offset, whichever pass found it first.
    unique: list[dict] = []
    seen_at: set[tuple[str, int]] = set()
    for e in edits:
        key = (e["file"], e["at"])
        if key in seen_at:
            continue
        seen_at.add(key)
        unique.append(e)
    return unique


def apply(edits: list[dict]) -> int:
    by_file: dict[str, list[dict]] = {}
    for e in edits:
        # Neither of these is a rewrite. `canvas-skip` is a note to a human that
        # the value has to go through `tokenColor()`; `manual-dark-ink` is a
        # decision that needs the fill's own on-colour, which is chosen by a
        # condition this script cannot read. Writing either one into the tree
        # would put prose in a style object.
        if e["kind"] in ("canvas-skip", "manual-dark-ink"):
            continue
        by_file.setdefault(e["file"], []).append(e)
    written = 0
    for rel, items in by_file.items():
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        for e in sorted(items, key=lambda x: -x["at"]):
            at = e["at"]
            before = e["before"]
            if text[at : at + len(before)].lower() != before.lower():
                raise SystemExit(f"{rel}:{e['line']} moved under us: {text[at:at+12]!r} != {before!r}")
            replacement = e["after"]
            if e["kind"] in ("chip-fill", "chip-fill-rgba") and text[at - 1] == "'":
                replacement = replacement
            text = text[:at] + replacement + text[at + len(before) :]
            written += 1
        path.write_text(text, encoding="utf-8")
    return written


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    edits = plan()
    kinds: dict[str, int] = {}
    for e in edits:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    for k in sorted(kinds):
        print(f"{k:>16}: {kinds[k]}")
    print(f"{'TOTAL':>16}: {len(edits)} sites in {len({e['file'] for e in edits})} files")
    if args.json:
        args.json.write_text(json.dumps(edits, indent=1), encoding="utf-8")
    if args.apply:
        print(f"written: {apply(edits)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
