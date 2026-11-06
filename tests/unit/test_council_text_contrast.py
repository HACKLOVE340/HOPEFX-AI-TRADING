"""The council's text meets WCAG AA (4.5:1) on the page, in both themes.

Read from the real stylesheet, so a token change that breaks contrast fails here.
Found by the contrast audit on 2026-10-23: the light-theme concern and clear chips
were 4.00:1 and 3.69:1, and the faint "not measured" text was 3.92:1 on dark and light.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "index.css"
CHIP_CSS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "components" / "ai" / "CouncilPanel.css"


def _lum(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    channels = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _block(css: str, selector: str) -> str:
    start = css.index(selector)
    end = css.index("\n  }", start)
    return css[start:end]


def _token(block: str, name: str) -> str:
    match = re.search(rf"--{re.escape(name)}:\s*(#[0-9a-fA-F]{{6}})\b", block)
    assert match, f"--{name} is not a hex token in this block"
    return match.group(1)


DARK = _block(CSS.read_text(encoding="utf-8"), '[data-theme="dark"] {')
LIGHT = _block(CSS.read_text(encoding="utf-8"), ':root[data-theme="light"] {')


@pytest.mark.parametrize("block_name, block", [("dark", DARK), ("light", LIGHT)])
def test_council_text_tokens_pass_aa_on_the_page(block_name, block):
    page = _token(block, "bg")
    for name in ("warn-ink", "ok-ink", "text-muted", "text-faint"):
        ratio = _ratio(_token(block, name), page)
        assert ratio >= 4.5, f"{block_name}: --{name} is {ratio:.2f}:1 on the page, needs 4.5"


def test_council_chips_use_the_text_safe_tokens():
    css = CHIP_CSS.read_text(encoding="utf-8")
    assert 'data-stance="concern"] .council-chip { color: var(--warn-ink)' in css
    assert 'data-stance="clear"] .council-chip { color: var(--ok-ink)' in css
    assert 'data-stance="unknown"] .council-chip { color: var(--text-muted)' in css
