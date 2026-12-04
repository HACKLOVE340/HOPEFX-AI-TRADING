"""Is there a REAL frontend build on disk, or only the placeholder conftest writes?

`conftest.py` writes a one-line `static/index.html` when none exists so the SPA
routes can be exercised without Node. Tests that need the compiled bundle
(hashed `assets/`) therefore cannot use "index.html exists" as the signal: in a
Python-only CI shard that placeholder is present and the bundle is not
(hosted run 47319785208).

Set ``HOPEFX_REQUIRE_FRONTEND_BUILD=1`` in a job that has run
``npm run build`` to turn the skip into a failure, so a build step that quietly
stopped producing output cannot make these tests vanish.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

PLACEHOLDER_MARK = "placeholder written by conftest"


def real_frontend_build_present(root: Path) -> bool:
    index = root / "static" / "index.html"
    if not index.is_file():
        return False
    if PLACEHOLDER_MARK in index.read_text(encoding="utf-8", errors="replace"):
        return False
    return (root / "static" / "assets").is_dir()


def skip_unless_real_frontend_build(root: Path) -> None:
    if real_frontend_build_present(root):
        return
    reason = (
        "no compiled frontend in static/ (only the conftest placeholder, or nothing) - run `npm run build` in frontend/"
    )
    if os.environ.get("HOPEFX_REQUIRE_FRONTEND_BUILD") == "1":
        pytest.fail(f"HOPEFX_REQUIRE_FRONTEND_BUILD=1 but {reason}")
    pytest.skip(reason)
