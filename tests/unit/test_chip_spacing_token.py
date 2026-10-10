"""The status-chip padding is a density token, not a literal (owner decision, 2026-10-09).

The merge added a Trading status pill with `px-1.5 py-0.5`, which is 6px and 2px
written as literal Tailwind spacing. A literal pixel is not in the density cascade,
so the pill could never respond to `[data-density]`. The owner chose to add a
chip token instead of raising the ratchet baseline.

These tests pin: the tokens exist in every density tier, all tiers carry the same
value (so the visible pill does not change at any density), Tailwind exposes them
as `px-chip-x` / `py-chip-y`, and the Trading pill uses them.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CSS = (ROOT / "frontend" / "src" / "index.css").read_text(encoding="utf-8")
TAILWIND = (ROOT / "frontend" / "tailwind.config.ts").read_text(encoding="utf-8")
TRADING = (ROOT / "frontend" / "src" / "pages" / "Trading.tsx").read_text(encoding="utf-8")


def _block(selector: str) -> str:
    at = CSS.index(selector)
    open_at = CSS.index("{", at)
    depth = 0
    for i in range(open_at, len(CSS)):
        if CSS[i] == "{":
            depth += 1
        elif CSS[i] == "}":
            depth -= 1
            if depth == 0:
                return CSS[open_at:i]
    raise AssertionError(f"unterminated block {selector}")


def _value(block: str, name: str) -> str | None:
    m = re.search(rf"{re.escape(name)}\s*:\s*([^;]+);", block)
    return m.group(1).strip() if m else None


TIERS = {
    "root": ":root",
    "promax": '[data-density="promax"]',
    "ultra": '[data-density="ultra"]',
    "comfortable": '[data-density="comfortable"]',
}


def test_chip_tokens_are_declared_in_root():
    root = _block(":root")
    assert _value(root, "--pad-chip-x") == "6px"
    assert _value(root, "--pad-chip-y") == "2px"


def test_every_density_tier_carries_the_same_chip_value():
    # Same value at every tier: the pill keeps its look, and no tier retunes it silently.
    for name, selector in TIERS.items():
        block = _block(selector)
        assert _value(block, "--pad-chip-x") == "6px", name
        assert _value(block, "--pad-chip-y") == "2px", name


def test_tailwind_exposes_chip_spacing_keys():
    assert "'chip-x': 'var(--pad-chip-x)'" in TAILWIND
    assert "'chip-y': 'var(--pad-chip-y)'" in TAILWIND


def test_trading_status_pill_uses_the_chip_tokens_not_literals():
    line = next(ln for ln in TRADING.splitlines() if "text-[9px] px-chip-x py-chip-y" in ln)
    assert "px-1.5" not in line
    assert "py-0.5" not in line
