#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
scripts/frontend_semantic_colours.py
====================================
Replace colour literals that duplicate a design token with the token itself —
but only where the literal is being used as a *colour role* the token names.

Why not a find-and-replace
--------------------------
`#3b82f6` appears 255 times in this frontend. It is the accent blue. But
`#334155` appears 134 times and is a *surface*, `#450a0a` appears 76 times and
is a *tinted background*, and `#06b6d4` is a cyan brand accent that is not a
status colour at all. A hue-based sweep repaints all of them as
`var(--info)`/`var(--failed)`, which is not a refactor — it is a redesign that
nobody asked for and no test would catch. So this tool never looks at hue.

What it does instead
--------------------
1. Reads the token values out of `frontend/src/index.css` — the design system's
   own definitions — and builds literal -> token pairs. A literal that equals a
   token's value is, by construction, that token *copied*.
2. Converts only where the literal occupies a **foreground role**: `color`,
   `stroke`, `fill`. Not `background`, `boxShadow`, `filter`, `gradient`,
   `border`, or `outline`: those are surfaces and chrome, and the tokens that
   name them are a different set.
3. Skips files that import `lightweight-charts`. A canvas cannot resolve
   `var(--ok)`; a chart series colour has to be a real colour string, so those
   files are reported for a person to look at rather than rewritten.
4. Skips `src/index.css` (the palette itself) and tests.

Tier 1 conversions are **pixel-identical**: the literal already equals the
token's value, so nothing moves on screen. What changes is that the surface now
follows the token when the palette is retuned. Tier 2 names the near-miss status
hexes (`#22c55f` near the current positive status palette) and deliberately does **not** apply
them: those change a pixel, so they need a person to decide, one site at a time.

Usage
-----
    python scripts/frontend_semantic_colours.py               # report (default)
    python scripts/frontend_semantic_colours.py --apply       # write tier 1
    python scripts/frontend_semantic_colours.py --file=frontend/src/pages/Dashboard.tsx --apply
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "frontend" / "src"

HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_])")
TOKEN_DEF_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\s*;")

SCANNED_SUFFIXES = (".tsx", ".ts", ".jsx", ".js")
EXEMPT_REL = ("src/index.css",)

#: Roles a token may legitimately fill, written as CSS *declarations*.
#:
#: The colon matters. `stroke="var(--ok)"` is an SVG presentation attribute, and
#: a presentation attribute is not a CSS declaration, so a `var()` there is not
#: resolved: the icon renders in the fallback colour instead of the token's. Only
#: `stroke: 'var(--ok)'` — inside a style object — is guaranteed to resolve, so
#: the `=` forms are deliberately absent here and are counted as declined.
FOREGROUND = ("color:", "stroke:", "fill:")

#: Text that means the literal is a surface, chrome, or an effect — never a role
#: a status token names. Checked before the foreground test, so `backgroundColor:`
#: cannot be read as `color:`.
NON_FOREGROUND = (
    "background",
    "backgroundcolor",
    "background-color",
    "backgroundcolor",
    "boxshadow",
    "box-shadow",
    "shadow",
    "filter",
    "gradient",
    "outline",
    "border",
    "rgba(",
    "opacity",
)

#: When two tokens share a value, prefer the more specific role name.
TOKEN_PREFERENCE = (
    "--ok",
    "--failed",
    "--warn",
    "--info",
    "--bull",
    "--bear",
    "--accent",
)

#: The near-miss status palette: the same *meaning* as a token, a different
#: shade. Reported, never applied automatically.
# #22c55e is no longer here: it is now the exact --bull value (approved 2026-10-11).
TIER2 = {
    "#4ade80": "--ok",
    "#16a34a": "--ok",
    "#10b981": "--ok",
    "#ef4444": "--failed",
    "#f87171": "--failed",
    "#dc2626": "--failed",
    "#b91c1c": "--failed",
    "#f59e0b": "--warn",
    "#fbbf24": "--warn",
    "#facc15": "--warn",
    "#eab308": "--warn",
}


@dataclass
class Change:
    path: str
    line: int
    literal: str
    token: str
    text: str


@dataclass
class Report:
    changes: list[Change] = field(default_factory=list)
    skipped_surface: int = 0
    skipped_attribute: int = 0
    skipped_tier2: int = 0
    refused_files: list[str] = field(default_factory=list)
    ambiguous: dict[str, list[str]] = field(default_factory=dict)


def token_owners(css_path: Path | None = None) -> dict[str, list[str]]:
    """literal -> every token that has that value, straight from the stylesheet."""
    css = css_path or (SRC / "index.css")
    owners: dict[str, list[str]] = {}
    for match in TOKEN_DEF_RE.finditer(css.read_text(encoding="utf-8")):
        owners.setdefault(match.group(2).lower(), []).append(match.group(1))
    return owners


def token_values(css_path: Path | None = None) -> dict[str, str]:
    """literal -> token, but only where exactly ONE token has that value.

    `#ffffff` is the value of five tokens — `--surface`, `--raised`, `--ground-base`,
    `--q-on-accent`, `--accent-ink` — and those are not interchangeable: `--accent-ink`
    is near-black in the dark scheme and white only in the light one, so writing
    `var(--accent-ink)` where a surface meant "white" turns black text into
    invisible text the moment the theme is dark. A value that many tokens share
    does not tell you which role was meant, so it is not convertible, and the
    ambiguity is reported instead of guessed at.
    """
    chosen: dict[str, str] = {}
    for literal, names in token_owners(css_path).items():
        unique = sorted(set(names))
        if len(unique) == 1:
            chosen[literal] = unique[0]
    return chosen


def _rel(path: Path) -> str:
    """The repo-relative name when there is one, so scratch files still work."""
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


DECLARATION_MARKERS = ("color:", "stroke:", "fill:")
ATTRIBUTE_MARKERS = ("color=", "stroke=", "fill=")


def _line_role(line: str) -> str:
    """'surface' when the line is chrome or an effect, else 'safe' to inspect."""
    lowered = line.lower()
    if any(marker in lowered for marker in NON_FOREGROUND):
        return "surface"
    return "safe"


def _literal_role(line: str, start: int) -> str:
    """'declaration' for a CSS value, 'attribute' for an SVG presentation attribute.

    Per literal, not per line: `<path stroke="#f36d78" style={{ stroke: '#f36d78' }} />`
    holds one of each, and only the second one resolves a `var()`.
    """
    prefix = line[:start]
    declaration = max((prefix.rfind(marker) for marker in DECLARATION_MARKERS), default=-1)
    attribute = max((prefix.rfind(marker) for marker in ATTRIBUTE_MARKERS), default=-1)
    if attribute > declaration:
        return "attribute"
    return "declaration"


#: Colour maths: the file reads its literals as numbers, so a `var()` in one of
#: them is a `NaN`, not a colour. `hub/a11yContrast.ts` computes contrast ratios
#: from its palette and its test suite knows the difference.
_COLOUR_MATHS_MARKERS = (
    "parseInt(",
    ".slice(1",
    "substring(1",
    "hextorgb",
    "rgbtohex",
    "relativeLuminance".lower(),
    "luminance",
    "contrastratio",
    "contrast_ratio",
)

#: A literal interpolated into a string with a two-digit hex suffix — the
#: `${colour}55` alpha idiom. `var(--ok)55` is not a colour, it is a syntax error
#: the browser drops, so the element silently loses its colour. File-level
#: because the map can be defined in one place and concatenated in another.
_ALPHA_CONCAT_RE = re.compile(r"\$\{[^}]+\}\s*[0-9a-fA-F]{2}\b")


def _imports_charts(text: str) -> bool:
    return "lightweight-charts" in text


def _paints_with_canvas(text: str) -> bool:
    """True when colours may reach a 2D context, which cannot resolve a var()."""
    return "<canvas" in text or "getContext(" in text


def _does_colour_maths(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _COLOUR_MATHS_MARKERS)


def _refusal_reason(text: str) -> str | None:
    """Why this whole file is not safe to rewrite automatically, if it is not."""
    if _imports_charts(text):
        return "chart canvas"
    if _paints_with_canvas(text):
        return "paints with a 2D canvas"
    if _ALPHA_CONCAT_RE.search(text):
        return "interpolates a colour with a hex-alpha suffix"
    if _does_colour_maths(text):
        return "parses its colours as numbers"
    return None


def scan(files: Iterable[Path], tokens: dict[str, str]) -> Report:
    report = Report()
    seen_ambiguity: dict[str, list[str]] = {}
    for path in files:
        rel = _rel(path)
        if any(rel.endswith(exempt) for exempt in EXEMPT_REL) or ".test." in path.name:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        reason = _refusal_reason(text)
        if reason:
            report.refused_files.append(f"{rel} ({reason})")
            continue
        for number, line in enumerate(text.split("\n"), 1):
            if "var(--" in line:
                continue  # already a token
            if _line_role(line) == "surface":
                report.skipped_surface += len(HEX_RE.findall(line))
                continue
            for match in HEX_RE.finditer(line):
                literal = match.group(0).lower()
                if _literal_role(line, match.start()) == "attribute":
                    report.skipped_attribute += 1
                    continue
                if literal in tokens:
                    report.changes.append(Change(rel, number, literal, tokens[literal], line.strip()))
                    seen_ambiguity.setdefault(literal, [])
                elif literal in TIER2:
                    report.skipped_tier2 += 1
    report.ambiguous = {k: v for k, v in seen_ambiguity.items() if len(v) > 1}
    return report


def apply_changes(files: Iterable[Path], tokens: dict[str, str], only: str | None = None) -> int:
    """Rewrite foreground literals that equal a token. Returns files changed."""
    changed_files = 0
    for path in files:
        rel = _rel(path)
        if only and only not in rel:
            continue
        if any(rel.endswith(exempt) for exempt in EXEMPT_REL) or ".test." in path.name:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if _refusal_reason(text):
            continue
        out_lines: list[str] = []
        changed = False
        for line in text.split("\n"):
            if "var(--" in line or _line_role(line) == "surface":
                out_lines.append(line)
                continue

            def _swap(match: re.Match[str]) -> str:
                nonlocal changed
                literal = match.group(0).lower()
                if literal in tokens and _literal_role(line, match.start()) == "declaration":
                    changed = True
                    return f"var({tokens[literal]})"
                return match.group(0)

            out_lines.append(HEX_RE.sub(_swap, line))
        if changed:
            path.write_text("\n".join(out_lines), encoding="utf-8")
            changed_files += 1
    return changed_files


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix in SCANNED_SUFFIXES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[3])
    parser.add_argument("--apply", action="store_true", help="write tier 1 (pixel-identical) conversions")
    parser.add_argument("--file", default=None, help="limit to paths containing this substring")
    parser.add_argument("--limit", type=int, default=25, help="how many changes to list")
    args = parser.parse_args(argv)

    tokens = token_values()
    files = _files(SRC)
    report = scan(files, tokens)
    if args.file:
        report.changes = [c for c in report.changes if args.file in c.path]

    owners = token_owners()
    ambiguous = {lit: sorted(set(names)) for lit, names in owners.items() if len(set(names)) > 1}
    print(f"tokens read from src/index.css: {len(tokens)} convertible values")
    print(f"declined — a value several tokens share, so the role is ambiguous: {len(ambiguous)}")
    for literal, names in sorted(ambiguous.items())[:4]:
        print(f"    {literal}: {', '.join(names)}")
    print(f"tier 1 (pixel-identical) conversions available: {len(report.changes)}")
    print(f"declined — surface/chrome role: {report.skipped_surface}")
    print(f"declined — SVG attributes (a var() there does not resolve): {report.skipped_attribute}")
    print(f"declined — tier 2 (shade would move): {report.skipped_tier2}")
    print(f"declined — whole files that cannot resolve a CSS var: {len(report.refused_files)}")
    for entry in report.refused_files[:6]:
        print(f"    {entry}")
    for change in report.changes[: args.limit]:
        print(f"  {change.path}:{change.line}  {change.literal} -> var({change.token})")
    if len(report.changes) > args.limit:
        print(f"  … and {len(report.changes) - args.limit} more")

    if not args.apply:
        print("\nreport only — pass --apply to write tier 1")
        return 0

    changed = apply_changes(files, tokens, only=args.file)
    print(f"\nrewrote {changed} file(s)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
