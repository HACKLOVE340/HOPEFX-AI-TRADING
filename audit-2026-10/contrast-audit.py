#!/usr/bin/env python3
"""
F-38 instrument: WCAG 2.1 AA contrast audit of the front-end theme tokens.

Reads frontend/src/index.css, enumerates every top-level theme block by
brace-matched selector (a naive regex silently returns the dark block for all
three themes -- that bug produced a retracted run), resolves each block as a
palette, and computes the WCAG 2.1 relative-luminance contrast ratio for every
foreground/background pair the audit cares about.

Usage:  python3 contrast-audit.py [repo_root]
Exit:   0 if no AA failure, 1 if any pair < 4.5:1
"""

# ruff: noqa: PLR2004 — dated audit artefact, kept byte-faithful to what ran:
# PLR2004 are measurement thresholds and scratch paths recorded as-is,
# not patterns to copy; structural findings are fixed in place.
import re
import sys
import os
from pathlib import Path

AA_TEXT = 4.5  # WCAG 2.1 SC 1.4.3 normal text
# Token names as they actually exist in index.css. Inventing plausible names
# (--text-primary, --danger, --hover) silently shrinks the pair set and reports a
# smaller failure count than the register -- the lists are asserted below.
# F-101 extended this list from 10 to 16. The ten are the palette's TEXT tokens;
# they are not the whole set of tokens the platform renders words in. `--ok`,
# `--degraded` and `--failed` carry the service-health labels on /system-status,
# `--ai-model` badges model and inference state, and `--bull`/`--bear` are price
# direction in the books — all text, none of them measured, because a list is a
# claim about a set and this one was narrower than the thing it described. The
# rendered pass is what exposed it: 7 elements on /system-status at 3.85:1 in a
# colour the gate had never looked at.
TARGETS = [
    "--text",
    "--text-strong",
    "--text-dim",
    "--text-muted",
    "--text-faint",
    "--gain",
    "--loss",
    "--warn",
    "--accent",
    "--link",
    "--ok",
    "--degraded",
    "--failed",
    "--ai-model",
    "--bull",
    "--bear",
]
SURFACES = ["--bg", "--surface", "--raised", "--sunken", "--surface-hover"]


# WCAG 2.1 relative-luminance: the sRGB transfer function's linear segment runs to
# 0.04045 (the specification's own name for the breakpoint is 0.04045).
SRGB_LINEAR_CUTOFF = 0.04045
# A hex colour is written as three or six digits; anything else is refused rather
# than padded or truncated into a colour nobody wrote.
SHORT_HEX_DIGITS = 3
FULL_HEX_DIGITS = 6
# This pass resolves three palettes (dark, light, the AI surface) and refuses to
# report if the parser returns fewer, because a parser regression returns one
# palette for every theme and reads as a clean run.
EXPECTED_THEME_BLOCKS = 3


def srgb_to_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= SRGB_LINEAR_CUTOFF else ((c + 0.055) / 1.055) ** 2.4


def luminance(hexstr):
    h = hexstr.strip().lstrip("#")
    if len(h) == SHORT_HEX_DIGITS:
        h = "".join(ch * 2 for ch in h)
    if len(h) != FULL_HEX_DIGITS:
        raise ValueError(f"not a hex colour: {hexstr!r}")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * srgb_to_lin(r) + 0.7152 * srgb_to_lin(g) + 0.0722 * srgb_to_lin(b)


def ratio(fg, bg):
    l1, l2 = luminance(fg), luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _clean_selector(head):
    """Selector text of a rule header.

    Comments are removed, then only the text after the last statement
    terminator (';' or '}') is kept. Without that second step the head of the
    first block also carries the file's '@import ...' and '@tailwind ...'
    directives, so '@layer base' is not recognised as an at-rule and the whole
    layer -- which is where all three theme palettes live -- is skipped.
    """
    head = re.sub(r"/\*.*?\*/", " ", head, flags=re.S)
    head = head.split(";")[-1].split("}")[-1]
    return " ".join(head.split()).strip()


def _sel_pos(head, i):
    """Offset of the selector text inside `head`, comments replayed as newlines."""
    nc = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), head, flags=re.S)
    nc = nc.split(";")[-1]
    if "}" in nc:
        nc = nc.split("}")[-1]
    lead = len(nc) - len(nc.lstrip())
    return i + len(head) - len(nc) + lead


AT_RULES = re.compile(r"@(layer|media|supports|container|scope)\b", re.I)
THEME_SEL = re.compile(r":root|data-theme|data-surface|\.theme|theme-", re.I)


def theme_blocks(css, origin=0, out=None, full=None):
    """Enumerate every rule block whose selector names a theme, recursing into
    @layer/@media/@supports.

    Recursion is required: index.css nests all three palettes inside @layer
    blocks, so a top-level-only walk finds none of them. Brace matching is also
    required: a regex that stops at the first '}' truncates a theme and mixes
    tokens between palettes -- that bug produced a retracted run in this audit.
    """
    if out is None:
        out = []
    if full is None:
        full = css  # top-level call: positions in `css` are absolute
    i, n = 0, len(css)
    while i < n:
        brace = css.find("{", i)
        if brace == -1:
            break
        head = css[i:brace]
        sel = _clean_selector(head)
        depth, j = 1, brace + 1
        while j < n and depth:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        if depth:
            break  # unbalanced file: stop, do not guess
        body = css[brace + 1 : j - 1]
        body_off = origin + brace + 1
        if sel.startswith("@"):
            if AT_RULES.match(sel):
                theme_blocks(body, body_off, out, full)
        elif THEME_SEL.search(sel):
            toks = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", body, re.I))
            # Every declaration is kept, whatever shape its value has. This used
            # to keep only values starting with "#", which silently DELETED a
            # token whose value was written as `var(--other)` — `--bg` on the AI
            # surface after F-100 — and a deleted surface is a pair that can
            # never fail while the summary went on counting it.
            toks = {k: v.strip() for k, v in toks.items()}
            if toks:
                line = full.count("\n", 0, origin + _sel_pos(head, i)) + 1
                out.append((sel, line, toks))
        i = j
    return out


def main():
    # The default used to be "..", which is the repository root only when the
    # caller happens to stand in audit-2026-10/. Run from the repository root —
    # the way every other script in this directory is run — it resolved to
    # /home/frontend/src/index.css and died with FileNotFoundError, so the
    # instrument that measures the theme could not be run at all.
    here = os.path.dirname(os.path.abspath(__file__))
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(here)
    path = os.path.join(root, "frontend", "src", "index.css")
    if not os.path.exists(path):
        print(f"no theme file at {path} — pass the repository root as the first argument")
        return 2
    raw = Path(path).read_text(encoding="utf-8")
    # Comments are blanked to spaces (newlines kept) BEFORE any parsing: a
    # comment is not a declaration, but '/* below --bg: wells, inputs, code */'
    # looks like one to a token regex and silently swallows the real --bg that
    # follows, dropping a theme surface from the pair set. Blanking preserves
    # every offset, so line numbers and brace positions stay exact.
    css = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
    blocks = theme_blocks(css)

    # The cascade, then one hop of var(). A scoped block that does not redeclare
    # a token inherits the base value -- which is how the AI surface's money
    # colours ARE the base ones -- so resolving per block alone would report a
    # shrunken palette for the surfaces that inherit most. And a value written
    # as `var(--other)` is resolved against the same scoped palette, because
    # that is what the browser does. Anything that is still not a hex after
    # that is a REFUSAL, not a skip: the point of this pass is that no pair it
    # counts goes unmeasured.
    # Exactly three blocks are themes, selected by the same selectors the
    # register names -- not "every block whose selector mentions :root", which
    # picked up two unrelated little `:root {}` blocks (1 and 3 tokens) further
    # down the file and used a 1-token dict as the base every other palette
    # inherits from. That bug resolved the AI surface against nothing and
    # reported 17 measurable tokens where there are ~150.
    def theme_block(fragment):
        return next(((sel, line, pal) for sel, line, pal in blocks if fragment in sel), None)

    dark_block = theme_block('[data-theme="dark"]')
    light_block = theme_block('[data-theme="light"]')
    ai_block = theme_block('[data-surface="ai"]')
    if not (dark_block and light_block and ai_block):
        print("could not identify the dark, light and AI theme blocks -- refusing to report")
        return 2
    # The dark block is `:root, [data-theme="dark"]` -- it IS the base, so a
    # scoped block that does not redeclare a token inherits from it.
    base_pal = dark_block[2]

    def resolve(pal):
        resolved, unresolved = {}, []
        for name, raw in pal.items():
            value, hops = raw, 0
            while (m := re.fullmatch(r"var\(\s*(--[a-z0-9-]+)\s*\)", value, re.I)) and hops < 2:
                nxt = pal.get(m.group(1), base_pal.get(m.group(1)))
                if nxt is None:
                    break
                value, hops = nxt, hops + 1
            if re.fullmatch(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}", value or ""):
                resolved[name] = value
            else:
                unresolved.append((name, raw))
        return resolved, unresolved

    themes_resolved = []
    for sel, line, pal in (dark_block, light_block, ai_block):
        # A scoped block's own declarations win; the base fills the rest.
        merged = {**base_pal, **pal}
        resolved, unresolved = resolve(merged)
        themes_resolved.append((sel, line, resolved))
        print(
            f"found theme block: {sel:<42s} index.css:{line:d}  "
            f"({len(resolved):d} of {len(merged):d} tokens measurable, {len(unresolved):d} not)"
        )
        bad = [(n, v) for n, v in unresolved if n in TARGETS + SURFACES]
        if bad:
            print(f"  UNMEASURABLE tokens this pass refuses to skip: {bad}")
            return 2
    found = {sel for sel, _, _ in blocks}
    required = ['[data-theme="dark"]', '[data-theme="light"]', '[data-surface="ai"]']
    missing = [r for r in required if not any(r in f for f in found)]
    if missing:
        print(f"EXPECTED palettes missing: {missing} -- refusing to report")
        return 2
    if len(blocks) < EXPECTED_THEME_BLOCKS:
        print(
            f"EXPECTED 3 theme blocks, found {len(blocks):d} -- refusing to report "
            "(a parser regression silently returns one palette for all themes)"
        )
        return 2
    # a target or surface that exists in no palette means the list drifted from
    # index.css; refuse rather than reporting a quietly shrunken pair set
    unknown = [t for t in TARGETS + SURFACES if not any(t in pal for _, _, pal in blocks)]
    if unknown:
        print(f"token names not found in any palette: {unknown} -- refusing to report")
        return 2
    failures = 0
    measured = 0
    per_theme = []
    for selector, line, pal in themes_resolved:
        print("=" * 78)
        print(f"theme {selector}  (index.css:{line:d})  bg={pal.get('--bg', '?')}")
        n0 = failures
        for tgt in TARGETS:
            for surf in SURFACES:
                if tgt == surf:
                    continue
                # No `continue` on a missing token: every pair in the list is
                # measured or the run is a refusal. `pairs checked` below is
                # therefore a count of pairs actually compared, not of pairs the
                # list implies -- those were different numbers (150 vs 145) for
                # as long as a value was written as var().
                assert tgt in pal and surf in pal, (selector, tgt, surf)
                r = ratio(pal[tgt], pal[surf])
                measured += 1
                if r < AA_TEXT:
                    failures += 1
                    print(
                        f"  FAIL {tgt:<16} {pal[tgt]:<9} on {surf:<10} {pal[surf]:<9} = {r:.2f}:1  "
                        f"(AA needs {AA_TEXT:.1f})"
                    )
        per_theme.append((selector.split("[")[-1].rstrip("], ") or selector, failures - n0))
    print("=" * 78)
    print(f"AA failures: {failures:d}  (themes=3, pairs measured={measured:d}, pairs skipped=0)")
    print("  per theme: " + ", ".join(f"{n}={c:d}" for n, c in per_theme))
    print(f"  tokens={len(TARGETS):d} surfaces={len(SURFACES):d}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
