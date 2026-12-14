"""The full suite needs both repository history and the ripgrep executable.

Default Actions checkouts contain a single commit and Ubuntu runners do not
promise an ``rg`` binary. Both prerequisites are exercised by real tests, so
the workflows running the suite must provision them explicitly.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


@pytest.mark.parametrize("workflow", ["ci.yml"])  # tests.yml no longer runs the suite (2026-12-14)
def test_full_suite_has_commit_history_and_ripgrep(workflow: str) -> None:
    source = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    # The checkout and package installation precede the full-suite invocation.
    suite = source.index("pytest tests/")
    checkout = source.rfind("uses: actions/checkout@", 0, suite)
    assert checkout >= 0
    assert "fetch-depth: 0" in source[checkout:suite], "HEAD~1 and origin/main require full history"
    assert "ripgrep" in source[checkout:suite], "capability and coverage scans invoke the rg binary"
