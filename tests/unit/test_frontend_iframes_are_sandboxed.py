# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""Every <iframe> the frontend renders carries a ``sandbox`` attribute.

The isolation invariant in docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md
(§2, "isolation everywhere"; §6 code-sandbox row) found that
``frontend/src/pages/Academy.tsx`` framed ``ep.video_url`` with no ``sandbox``
at all, so third-party video pages got every capability a frame can be given
(top navigation, forms, popups, downloads). The other two frames already had a
sandbox. This test reads the source, so it runs without node_modules, and a new
unsandboxed frame fails it.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "frontend" / "src"
_IFRAME = re.compile(r"<iframe\b(.*?)/?>", re.DOTALL)


def _frames() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for path in sorted(_SRC.rglob("*.tsx")):
        rel = path.relative_to(_ROOT).as_posix()
        if "/test/" in rel or rel.endswith(".test.tsx"):
            continue
        for match in _IFRAME.finditer(path.read_text(encoding="utf-8")):
            found.append((rel, match.group(1)))
    return found


def test_the_scan_sees_the_known_frames():
    files = {rel for rel, _ in _frames()}
    assert "frontend/src/pages/Academy.tsx" in files, "the scan must observe something before it can vouch for it"


def test_every_iframe_is_sandboxed():
    missing = [rel for rel, attrs in _frames() if "sandbox=" not in attrs]
    assert not missing, f"iframe without a sandbox attribute in: {missing}"


def test_academy_video_frame_is_narrow():
    attrs = next(a for rel, a in _frames() if rel.endswith("pages/Academy.tsx"))
    sandbox = re.search(r'sandbox="([^"]*)"', attrs).group(1).split()
    for flag in ("allow-top-navigation", "allow-forms", "allow-downloads", "allow-modals"):
        assert flag not in sandbox, f"a video player does not need {flag}"
    assert "referrerPolicy=" in attrs
