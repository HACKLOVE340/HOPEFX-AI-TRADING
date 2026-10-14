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
import re
import sys
import os
from pathlib import Path

AA_TEXT = 4.5          # WCAG 2.1 SC 1.4.3 normal text
# Token names as they actually exist in index.css. Inventing plausible names
# (--text-primary, --danger, --hover) silently shrinks the pair set and reports a
# smaller failure count than the register -- the lists are asserted below.
TARGETS = ["--text", "--text-strong", "--text-dim", "--text-muted", "--text-faint",
           "--gain", "--loss", "--warn", "--accent", "--link"]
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
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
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
        full = css          # top-level call: positions in `css` are absolute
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
            break                      # unbalanced file: stop, do not guess
        body = css[brace + 1:j - 1]
        body_off = origin + brace + 1
        if sel.startswith("@"):
            if AT_RULES.match(sel):
                theme_blocks(body, body_off, out, full)
        elif THEME_SEL.search(sel):
            toks = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", body, re.I))
            toks = {k: v.strip() for k, v in toks.items() if v.strip().startswith("#")}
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
    css = re.sub(r"/\*.*?\*/",
                 lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
    blocks = theme_blocks(css)
    for sel, line, pal in blocks:
        print(f'found theme block: {sel:<42s} index.css:{line:d}  ({len(pal):d} hex tokens)')
    found = {sel for sel, _, _ in blocks}
    required = ['[data-theme="dark"]', '[data-theme="light"]', '[data-surface="ai"]']
    missing = [r for r in required if not any(r in f for f in found)]
    if missing:
        print(f"EXPECTED palettes missing: {missing} -- refusing to report")
        return 2
    if len(blocks) < EXPECTED_THEME_BLOCKS:
        print(f"EXPECTED 3 theme blocks, found {len(blocks):d} -- refusing to report "
      "(a parser regression silently returns one palette for all themes)")
        return 2
    # a target or surface that exists in no palette means the list drifted from
    # index.css; refuse rather than reporting a quietly shrunken pair set
    unknown = [t for t in TARGETS + SURFACES
               if not any(t in pal for _, _, pal in blocks)]
    if unknown:
        print(f"token names not found in any palette: {unknown} -- refusing to report")
        return 2
    failures = 0
    per_theme = []
    for selector, line, pal in blocks:
        print("=" * 78)
        print(f'theme {selector}  (index.css:{line:d})  bg={pal.get("--bg", "?")}')
        n0 = failures
        for tgt in TARGETS:
            if tgt not in pal:
                continue
            for surf in SURFACES:
                if surf not in pal:
                    continue
                if tgt == surf:
                    continue
                r = ratio(pal[tgt], pal[surf])
                if r < AA_TEXT:
                    failures += 1
                    print(f"  FAIL {tgt:<16} {pal[tgt]:<9} on {surf:<10} {pal[surf]:<9} = {r:.2f}:1  "
      f"(AA needs {AA_TEXT:.1f})")
        per_theme.append((selector.split("[")[-1].rstrip("], ") or selector, failures - n0))
    print("=" * 78)
    print(f"AA failures: {failures:d}  (themes={len(blocks):d}, "
      f"pairs checked={len(TARGETS) * len(SURFACES) * len(blocks):d})")
    print("  per theme: " + ", ".join(f'{n}={c:d}' for n, c in per_theme))
    print(f'  tokens={len(TARGETS):d} surfaces={len(SURFACES):d}')
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
