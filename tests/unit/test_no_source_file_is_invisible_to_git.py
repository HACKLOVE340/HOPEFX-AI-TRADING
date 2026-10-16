# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_no_source_file_is_invisible_to_git.py
=====================================================
Frontend source that git cannot see is frontend source the build cannot have.

`.gitignore` carries the usual Python-venv patterns, and `lib/` is one of them.
Written without a leading slash, that pattern matches **any** directory named
`lib` at any depth. Two exemptions were added over time for the directories that
existed then — `frontend/src/lib/` and `frontend/vendor/braces/lib/` — and the
rule was fine right up until a feature grew its own `lib/`:

    frontend/src/features/chart-bot/lib/timeframeState.ts
    frontend/src/features/chart-bot/lib/nuclearProtocol.ts

`git status` reported nothing for either file. Both are imported by the chart-bot
components, so **a clean clone would not have built**, and the failure would have
appeared in someone else's checkout as `Module not found: ../lib/timeframeState`
while the author's machine built perfectly — the worst shape a packaging defect
can take, because the author cannot reproduce it.

This is the class of failure the repo's own rules care most about: it is not a
missing feature, it is a *silent* one. Nothing on screen, nothing in a log, and a
green build locally. So the check is a ratchet rather than a one-off repair: no
TypeScript source under the app trees may be ignored by git, ever, and the two
files that found it are asserted to be visible.

A note on what this does *not* test: it does not care whether a file is staged
or committed (a developer may legitimately add a file later in the same session).
It cares that git can see it at all.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

_REPO_ROOT = Path(__file__).resolve().parents[2]

# The app trees, not the vendored ones: `frontend/vendor/` is deliberately ignored
# except for one attested package, and asserting over it would fight that decision.
_APP_TREES = (
    "frontend/src",
    "dashboard/src",
)

#: The files that exposed the rule. Named here so the exemption cannot be dropped silently.
_MUST_BE_VISIBLE = (
    "frontend/src/features/chart-bot/lib/timeframeState.ts",
    "frontend/src/features/chart-bot/lib/nuclearProtocol.ts",
)


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_no_typescript_source_is_ignored_by_git():
    """Every .ts/.tsx under the app trees must be visible to git."""
    ignored = _git("ls-files", "--others", "--ignored", "--exclude-standard", "--", *_APP_TREES).splitlines()
    offenders = sorted(p for p in ignored if p.endswith((".ts", ".tsx")))

    assert not offenders, (
        "git ignores TypeScript source the build imports — a clean clone will not build:\n  "
        + "\n  ".join(offenders)
        + "\nFix .gitignore with an explicit exemption (the existing style is `!path/to/lib/`)."
    )


def test_the_two_files_that_exposed_the_rule_are_visible_to_git():
    for relative in _MUST_BE_VISIBLE:
        path = _REPO_ROOT / relative
        assert path.is_file(), f"{relative} is missing from the working tree"
        # `check-ignore` exits 0 when the path IS ignored — which is the failure.
        ignored = subprocess.run(
            ["git", "check-ignore", "--quiet", relative],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        ).returncode
        assert ignored != 0, f"git ignores {relative} — it is imported by the chart-bot components"


def test_the_ignore_rule_that_caused_it_is_still_explained():
    """A bare `lib/` will keep matching new directories; the exemptions are what make it safe.

    Asserted as text so that deleting an exemption is a decision someone makes on
    purpose, with this test in front of them, rather than a tidy-up.
    """
    text = (_REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "\nlib/\n" in text, "the Python-venv `lib/` pattern changed — re-check every exemption"
    for exemption in _APP_TREES:
        assert f"!{exemption}/features/chart-bot/lib/" in text or f"!{exemption}/lib/" in text, (
            f"no exemption covers {exemption}/**/lib/ — a feature's own lib/ will be invisible again"
        )
