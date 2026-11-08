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
        out = out[: m.start()] + new_chunk + out[m.end() :]
    return out, notes


# ── the class form of the same chip ──────────────────────────────────────────
#
# A Tailwind class string is a style object that the JIT compiler expands, and it
# hides the same defect one step further out:
#
#     'bg-red-500/20 text-red-400'      a 20 % red wash with red text on it
#     'bg-green-950 text-green-400'     a deep green panel with green text
#
# With the stock families re-pointed at their role tokens (F-108), those two are
# `rgba(--loss, .2)` under `--loss` — the tint case that has no legible alpha —
# and `--loss` on a literal near-black green, which is 3.0:1 in the light theme.
# Both take the same fix as the style-object form: the neutral ground, the hue
# for the ink, the hue for the edge.
FAMILY_TOKEN = {
    "green": "gain",
    "emerald": "gain",
    "teal": "gain",
    "lime": "gain",
    "red": "loss",
    "rose": "loss",
    "pink": "loss",
    "amber": "warn",
    "yellow": "warn",
    "orange": "warn",
    "blue": "link",
    "sky": "link",
    "cyan": "link",
    "indigo": "link",
    "purple": "ai-model",
    "violet": "ai-model",
    "fuchsia": "ai-model",
}
CLASS_STRING = re.compile(r"""(['"])((?:(?!\1)[^\n]){0,400}?)\1""")


def transform_classes(text: str, where: str) -> tuple[str, list[str]]:
    """Rewrite every class string that paints text and ground in one hue."""
    notes: list[str] = []

    def fix_token_tint(m: re.Match) -> str:
        # The same chip written with an arbitrary value and an alpha modifier:
        # `bg-[var(--bull)]/10 text-[var(--bull)]`. The hue, not the family, is
        # in the class name, so the reason is the identical one: the ink is the
        # fill. 46 sites, and until F-112 they were not even painting a fill —
        # `rgb(var(--bull-rgb) / 0.1)` was invalid at computed-value time, the
        # declaration was dropped and the chip had no ground at all, which hid
        # the defect from the rendered pass instead of exposing it.
        quote, body = m.group(1), m.group(2)
        pairs = re.findall(r"\bbg-\[var\((--[a-z0-9-]+)\)\]/\d+", body)
        hit = [tok for tok in pairs if f"text-[var({tok})]" in body]
        if not hit:
            return m.group(0)
        out = body
        for tok in dict.fromkeys(hit):
            out = re.sub(rf"bg-\[var\({re.escape(tok)}\)\]/\d+", "bg-[var(--raised)]", out)
        if out == body:
            return m.group(0)
        notes.append(f"{where}: {body[:70]} -> {out[:70]}")
        return quote + out + quote

    def fix(m: re.Match) -> str:
        quote, body = m.group(1), m.group(2)
        bgs = {f for f, _ in re.findall(r"\bbg-([a-z]+)-(\d{2,3})(?:/\d+)?", body)}
        txs = {f for f, _ in re.findall(r"\btext-([a-z]+)-(\d{2,3})", body)}
        hues = {FAMILY_TOKEN[f] for f in bgs if f in FAMILY_TOKEN} & {FAMILY_TOKEN[f] for f in txs if f in FAMILY_TOKEN}
        if not hues:
            return m.group(0)
        hue = sorted(hues)[0]
        out = body
        out = re.sub(
            rf"\bbg-({'|'.join(f for f, t in FAMILY_TOKEN.items() if t == hue)})-\d{{2,3}}(?:/\d+)?",
            "bg-[var(--raised)]",
            out,
        )
        out = re.sub(
            rf"\btext-({'|'.join(f for f, t in FAMILY_TOKEN.items() if t == hue)})-\d{{2,3}}",
            f"text-[var(--{hue})]",
            out,
        )
        out = re.sub(
            rf"\bborder-({'|'.join(f for f, t in FAMILY_TOKEN.items() if t == hue)})-\d{{2,3}}(?:/\d+)?",
            f"border-[var(--{hue})]",
            out,
        )
        if out == body:
            return m.group(0)
        notes.append(f"{where}: {body[:70]} -> {out[:70]}")
        return quote + out + quote

    text = CLASS_STRING.sub(fix_token_tint, text)
    return CLASS_STRING.sub(fix, text), notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report only, write nothing")
    args = ap.parse_args()

    changed = 0
    notes: list[str] = []
    for p in sorted(SRC.rglob("*.tsx")):
        text = p.read_text()
        new, file_notes = transform(text, str(p.relative_to(ROOT)))
        new, class_notes = transform_classes(new, str(p.relative_to(ROOT)))
        file_notes += class_notes
        if new != text:
            notes += file_notes
            changed += 1
            if not args.check:
                p.write_text(new)

    for n in notes:
        print("  " + n)
    print(
        f"\n{len(notes)} rewrite(s) across {changed} file(s)" + ("  (--check: nothing written)" if args.check else "")
    )
    if args.check and notes:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
