# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Symlink integrity tests.

Ensures that:
1. No symlink in the repository is broken (points to a non-existent target).
2. No symlink in the repository uses an absolute target (e.g. /workspaces/...),
   which breaks portability across developer environments, Docker, and CI runners
   (such as GitHub Pages Jekyll build).
3. All symlinks resolve to targets located within the repository root.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

try:
    import pytest

    pytestmark = [pytest.mark.unit]
except ImportError:
    pass

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_repo_symlinks(root: Path) -> list[Path]:
    """Find all symlinks in the git repository, excluding .git and venv."""
    symlinks: list[Path] = []
    ignored_parts = {".git", "venv", ".venv", "node_modules", "_site", "dist"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ignored_parts]
        for name in filenames + dirnames:
            full_path = Path(dirpath) / name
            if full_path.is_symlink():
                symlinks.append(full_path)
    return symlinks


def verify_no_broken_or_absolute_symlinks_in_repo() -> None:
    """Every symlink in the repository must be relative and resolve to an existing target."""
    symlinks = _find_repo_symlinks(REPO_ROOT)
    assert symlinks, "Expected at least one symlink in the repository."

    broken: list[str] = []
    absolute: list[str] = []
    outside_repo: list[str] = []

    for link in symlinks:
        rel_link = link.relative_to(REPO_ROOT)
        target = os.readlink(link)

        if os.path.isabs(target):
            absolute.append(f"{rel_link} -> {target}")

        if not link.exists():
            broken.append(f"{rel_link} -> {target}")
            continue

        resolved = link.resolve()
        try:
            resolved.relative_to(REPO_ROOT)
        except ValueError:
            outside_repo.append(f"{rel_link} -> {resolved}")

    assert not absolute, (
        f"Found {len(absolute)} absolute symlink(s) in repository (must be relative): {absolute}"
    )
    assert not broken, f"Found {len(broken)} broken symlink(s) in repository: {broken}"
    assert not outside_repo, (
        f"Found {len(outside_repo)} symlink(s) pointing outside repository: {outside_repo}"
    )


def verify_shellcheckrc_and_hadolint_symlinks_are_relative() -> None:
    """.shellcheckrc and .hadolint.yaml must point to relative paths under .qlty/configs/."""
    for filename in [".shellcheckrc", ".hadolint.yaml"]:
        link_path = REPO_ROOT / filename
        assert link_path.is_symlink(), f"{filename} should be a symlink."
        target = os.readlink(link_path)
        assert not os.path.isabs(target), (
            f"{filename} target {target!r} must be relative."
        )
        expected_target = f".qlty/configs/{filename}"
        assert target == expected_target, (
            f"{filename} target is {target!r}, expected {expected_target!r}"
        )
        assert link_path.exists(), f"{filename} symlink target does not exist on disk."


class TestSymlinkIntegrity(unittest.TestCase):
    def test_no_broken_or_absolute_symlinks_in_repo(self) -> None:
        verify_no_broken_or_absolute_symlinks_in_repo()

    def test_shellcheckrc_and_hadolint_symlinks_are_relative(self) -> None:
        verify_shellcheckrc_and_hadolint_symlinks_are_relative()


if __name__ == "__main__":
    unittest.main()
