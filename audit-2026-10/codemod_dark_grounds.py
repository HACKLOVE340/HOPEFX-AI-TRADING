#!/usr/bin/env python3
"""F-103: dark-ground and fixed-role literals in DOM styles become theme tokens.

## What distinguishes a defect from a pin

`tailwind.config.ts` already maps the neutral ramp and hues 300–700 to per-theme
`-rgb` tokens (F-43/F-108), so a **class** like `bg-slate-800 text-slate-400` follows
the theme. The defect class is the one the register names: a **raw colour in a style
object or an imperative `style.x` write**, where no token is involved at all. Those are
the sites the earlier conversion campaigns (`codemod_theme_literals.py`,
`codemod_same_role_tint.py`) could not reach, because they are not `var()` references
and not role veils — they are hexes chosen for the dark theme and then used in both.

Two sub-classes are swept here:

* **dark grounds** — `#1e293b`, `#0c2340`, `#1c2438`, `#1c1200`, `#0f1f35`, … used as a
  `background`/`border` because the page was designed dark. In the light theme they
  paint dark boxes on a paper ground.
* **fixed-role rgba** — `rgba(248,113,113,0.3)` beside a `color: 'var(--loss)'` on the
  same element. The role has a token with an `-rgb` twin; the alpha belongs to the role
  and the role belongs to the theme.

## Pins, and why each one stays a literal

A pin is a decision, not an omission. `--check` asserts every pin below still exists: a
pin whose site has gone is a stale decision and must be deleted, or it silently becomes
a place where the defect could come back un-noticed.

* `theme_switcher` — the hexes **are** the token values being written.
* `canvas` — lightweight-charts and QR/canvas renderers cannot read `var()`.
* `colour_blind_palette` — Okabe-Ito values; fixing them is the point.
* `map_chrome` — Leaflet controls/popups over an always-dark basemap.
* `dark_panel_aesthetic` — command-centre pages that are deliberately dark in both
  themes (the AI scope restates dark values for them); each was contrast-verified by a
  rendered-contrast walk.
* `scrim_and_shadow` — `rgba(0,0,0,a)` overlays; theme-independent by construction.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SRC = Path("frontend/src")

# ── exact replacements, grouped by intent ───────────────────────────────────────
# (literal, replacement, why) — applied wherever the literal appears outside a pin.
EXACT: list[tuple[str, str, str]] = [
    # imperative border writes that painted a dark border in the light theme
    ("'#1e293b'", "'var(--border-strong)'", "imperative border write (F-103)"),
    ("'1px solid #1e293b'", "'1px solid var(--border)'", "table row rule"),
    # dark grounds on pages that otherwise follow the theme
    ("'#0f172a55'", "'rgb(var(--slate-900-rgb) / 0.33)'", "zebra row stripe"),
    ("'#0c2340'", "'color-mix(in srgb, var(--accent) 12%, var(--surface))'", "selected row"),
    ("'#1c2438'", "'var(--raised)'", "strategy card ground"),
    ("'#06b6d444'", "'color-mix(in srgb, var(--info) 27%, transparent)'", "team card border"),
    ("'1px solid #4c1d95'", "'1px solid color-mix(in srgb, var(--ai-model) 40%, transparent)'", "ai-model border"),
    ("'1px solid #4c1d9533'", "'1px solid color-mix(in srgb, var(--ai-model) 20%, transparent)'", "ai-model border"),
    ("'1px solid #d97706'", "'1px solid var(--warn)'", "warn border"),
    ("'1px solid #1d4ed8'", "'1px solid var(--focus)'", "focus border"),
    ("'#fca5a5'", "'var(--loss)'", "danger ink"),
    ("'#fef2f2'", "'var(--on-solid)'", "ink on a solid ground"),
    ("'#eff6ff'", "'var(--on-solid)'", "ink on a solid ground"),
    ("'#78350f'", "'color-mix(in srgb, var(--warn) 45%, transparent)'", "banner border"),
    # severity grounds (log lines) — veils pinned to their underlay
    ("'#1c1200'", "'color-mix(in srgb, var(--warn) 12%, var(--surface))'", "warning log ground"),
    ("'#1a0000'", "'color-mix(in srgb, var(--loss) 9%, var(--surface))'", "error log ground"),
    ("'#2d0000'", "'color-mix(in srgb, var(--loss) 11%, var(--surface))'", "critical log ground"),
    # white used as a tint: it cannot adapt, so a light theme sees nothing
    ("'rgba(255,255,255,0.04)'", "'var(--surface-hover)'", "inactive tab tint"),
    ("'rgba(255,255,255,0.7)'", "'var(--on-solid-dim)'", "ink on a solid header"),
    ("rgba(255,255,255,0.1)`", "color-mix(in srgb, var(--text-faint) 30%, transparent)`", "spinner track"),
    # <style> hover rules inside superadmin components
    ("background: #0f1f35 !important;", "background: var(--surface-hover) !important;", "row hover"),
    ("background: #1e293b !important;", "background: var(--surface-hover) !important;", "tab hover"),
]

# ── fixed-role rgba → role token with the same alpha ────────────────────────────
# The role colours below are the dark-theme values that were hardcoded; the token
# resolves per theme, which is the point.
ROLE_RGBA: dict[str, str] = {
    "74,222,128": "gain",  # green-400
    "52,211,153": "gain",  # emerald-400
    "251,191,36": "warn",  # amber-400
    "217,119,6": "warn",  # amber-600
    "248,113,113": "loss",  # red-400
    "239,68,68": "loss",  # red-500
    "96,165,250": "link",  # blue-400
    "59,130,246": "link",  # blue-500
    "0,212,255": "info",  # cyan
    "148,163,184": "slate-400",  # neutral
    "139,92,246": "ai-model",  # violet-500
    "255,184,0": "warn",  # amber brand value
    "0,230,118": "bull",  # market up
    "255,23,68": "bear",  # market down
    "255,59,92": "bear",  # market down (chart variant)
}
RGBA_RE = re.compile(r"rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*([0-9.]+)\s*\)")

# ── pins: (path, marker, reason) ────────────────────────────────────────────────
PINS: list[tuple[str, str, str]] = [
    (
        "frontend/src/pages/settings/AppearanceSection.tsx",
        "#1e293b",
        "theme_switcher: these hexes are the token values",
    ),
    ("frontend/src/components/CandleChart.tsx", "#1e293b", "canvas: lightweight-charts cannot read var()"),
    ("frontend/src/components/LineChart.tsx", "#ffffff", "canvas: chart background"),
    ("frontend/src/components/charts/AIChart.tsx", "#ffb800", "canvas: chart line colours"),
    ("frontend/src/components/charts/EquityCurveChart.tsx", "rgba(0,212,255", "canvas: area gradient"),
    ("frontend/src/components/QRCode.tsx", "#1e293b", "canvas: QR renderer defaults (inverted QR still scans)"),
    ("frontend/src/pages/settings/AccessibilitySection.tsx", "#0077bb", "colour_blind_palette: Okabe-Ito values"),
    (
        "frontend/src/components/GlobalAttackMap.tsx",
        "#1e293b",
        "map_chrome: Leaflet controls over an always-dark basemap",
    ),
    ("frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx", "#20304a", "dark_panel_aesthetic"),
    ("frontend/src/components/ai/GenerationWorkbench.tsx", "#20304a", "dark_panel_aesthetic"),
    ("frontend/src/components/ai/AIChat.tsx", "#1e4a7f", "dark_panel_aesthetic: own-message bubble"),
    ("frontend/src/pages/Trading.tsx", "#00e67630", "canvas: lightweight-charts candle colours"),
    ("frontend/src/pages/TermsAndRiskDisclosure.tsx", "rgba(15,23,42", "page_band: deliberate dark band, inks walked"),
    ("frontend/src/components/GlobalAttackMap.tsx", "rgba(15,23,42", "map_chrome: dark controls over the basemap"),
    ("frontend/src/components/charts/EquityCurveChart.tsx", "rgba(255,59,92", "canvas: drawdown series colour"),
    (
        "frontend/src/features/chart-bot/components/NuclearCandleChart.tsx",
        "rgba(59,130,246",
        "canvas: chart series/cone options",
    ),
    (
        "frontend/src/features/chart-bot/components/NuclearEquityPanel.tsx",
        "rgba(239,68,68",
        "canvas: chart data colours",
    ),
    ("frontend/src/features/chart-bot/utils/design-tokens.ts", "rgba(251,191,36", "canvas: chart-bot palette table"),
    ("frontend/src/pages/Dashboard.tsx", "topColor", "canvas: area series options beside DOM styles"),
    ("frontend/src/pages/PnLDashboard.tsx", "topColor", "canvas: area series options beside DOM styles"),
    ("frontend/src/pages/WalkForward.tsx", "#fb923c", "categorical: 8 chart series hues, tokens would collide"),
    ("frontend/src/pages/GeopoliticalRiskPage.tsx", "#84cc16", "categorical: map-layer legend hues"),
    ("frontend/src/components/panels/OrderBookDepth.tsx", "rgba(0,230,118", "canvas: depth chart bars"),
    (
        "frontend/src/components/panels/LiveSignalFeed.tsx",
        "rgba(0,230,118",
        "keyframes: pulse ring from the bull colour",
    ),
]

SKIP_FILES = {"frontend/src/test"}


def _targets(root: Path):
    src = root / SRC
    for path in sorted(src.rglob("*.ts*")):
        rel = path.relative_to(root).as_posix()
        if not rel.endswith((".ts", ".tsx")):
            continue
        if rel.endswith(".d.ts") or ".test." in rel or rel.startswith("frontend/src/test"):
            continue
        yield rel, path


def scan(root: Path) -> dict[str, list[tuple[int, str, str]]]:
    """path -> [(line, literal, preview)] for sites a sweep would touch."""
    found: dict[str, list[tuple[int, str, str]]] = {}
    exact = {lit for lit, _, _ in EXACT}
    for rel, path in _targets(root):
        text = path.read_text(encoding="utf-8")
        pinned = {marker for p, marker, _ in PINS if p == rel}
        for pin_path, marker, _ in PINS:
            if pin_path == rel and marker not in text:
                raise SystemExit(f"stale pin: {rel} no longer contains {marker!r} — delete the pin")
        if pinned:
            # A pin names a FILE: a canvas renderer cannot read var() anywhere inside it, and a
            # line-level filter silently missed the neighbours of a marked line
            # (design-tokens.ts: the spread was pinned while its `bg:`/`cyan:` siblings were
            # reported and had to be restored by hand). The marker check above keeps the pin
            # honest, so an exemption cannot outlive the thing it describes.
            continue
        # comments are prose: the register itself quotes these literals
        stripped = re.sub(r"(?m)^(\s*)//[^\n]*", lambda m: " " * len(m.group(0)), text)
        stripped = re.sub(r"/\*[\s\S]*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), stripped)
        for i, line in enumerate(stripped.splitlines(), 1):
            for lit in exact:
                if lit in line and lit.strip("'\"") not in pinned and "var(--" not in line.split(lit)[0][-14:]:
                    found.setdefault(rel, []).append((i, lit, line.strip()[:110]))
            if any(marker in line for marker in pinned):
                continue
            for m in RGBA_RE.finditer(line):
                key = f"{m.group(1)},{m.group(2)},{m.group(3)}"
                if key in ROLE_RGBA and "0,0,0" not in key:
                    found.setdefault(rel, []).append((i, m.group(0), line.strip()[:110]))
    return found


def apply(root: Path) -> tuple[int, int]:
    sites = scan(root)
    exact_count = rgba_count = 0
    for rel, _hits in sites.items():
        path = root / rel
        text = path.read_text(encoding="utf-8")
        pinned = {marker for p, marker, _ in PINS if p == rel}
        if pinned:
            continue  # scan() has already checked the pin still describes this file
        for lit, repl, _ in EXACT:
            # compare unquoted: the pin records the colour, the code carries quotes
            if lit.strip("'\"") in pinned:
                continue
            n = text.count(lit)
            if n:
                text = text.replace(lit, repl)
                exact_count += n
        # role rgba — line by line, skipping pins
        out = []
        for line in text.split("\n"):
            if any(marker in line for marker in pinned):
                out.append(line)
                continue

            def sub(m: re.Match[str]) -> str:
                nonlocal rgba_count
                key = f"{m.group(1)},{m.group(2)},{m.group(3)}"
                role = ROLE_RGBA.get(key)
                if not role or key == "0,0,0":
                    return m.group(0)
                rgba_count += 1
                return f"rgb(var(--{role}-rgb) / {m.group(4)})"

            out.append(RGBA_RE.sub(sub, line))
        path.write_text("\n".join(out), encoding="utf-8")
    return exact_count, rgba_count


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true", help="report sites without writing")
    ap.add_argument("--dump-map", action="store_true", help="write the map the frontend gate reads")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.dump_map:
        out = root / "audit-2026-10" / "dark_grounds_map.json"
        out.write_text(
            json.dumps(
                {
                    "note": (
                        "Exported by audit-2026-10/codemod_dark_grounds.py. "
                        "frontend/src/test/theme_token_sweep.test.ts reads this so the sweep and the gate "
                        "cannot drift apart."
                    ),
                    "exact": [lit for lit, _, _ in EXACT],
                    "role_rgba": sorted(ROLE_RGBA.values()),
                    "role_rgba_map": ROLE_RGBA,
                    "pins": [{"path": p, "marker": m, "reason": r} for p, m, r in PINS],
                },
                indent=1,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"codemod_dark_grounds: map written to {out}")
        return 0
    if args.check:
        sites = scan(root)
        total = sum(len(v) for v in sites.values())
        print(json.dumps({k: len(v) for k, v in sorted(sites.items())}, indent=1))
        print(f"codemod_dark_grounds: {total} site(s) across {len(sites)} file(s) remain")
        return 1 if total else 0
    e, r = apply(root)
    print(f"codemod_dark_grounds: {e} literal replacement(s), {r} role-rgba site(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
