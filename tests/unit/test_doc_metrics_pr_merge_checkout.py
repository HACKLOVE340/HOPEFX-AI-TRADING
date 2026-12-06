# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The one-commit tolerance on branch distance survives a pull-request merge checkout.

`scripts/doc_metrics.py::_accepted` lets a document state the branch distance
as it was one commit ago, because `pre-commit` runs before the commit exists.
"One commit ago" was spelled `HEAD~1`, HEAD's FIRST parent.

Hosted CI on a pull request does not check out the branch. It checks out
`refs/pull/<n>/merge`, a synthetic merge commit whose first parent is the tip of
`main` and whose second parent is the branch. There `HEAD~1` is `main` itself,
at distance 0, so the tolerance compared the branch's figure with main's.
Found by hosted CI on PR 420, where
`test_doc_metrics.py::test_the_distance_one_commit_ago_is_also_accepted` read
`assert 0 == (963 - 1)`.

The branch's own previous commit in that checkout is `HEAD^2`. These tests build
the three shapes in a scratch repository rather than relying on whichever shape
the real checkout happens to have.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
        stdin=subprocess.DEVNULL,
    ).stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """main: base -> m1.  branch (from base): b1 -> b2.  origin/main = m1."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "base")
    _git(tmp_path, "checkout", "-q", "-b", "branch")
    _commit(tmp_path, "b1")
    _commit(tmp_path, "b2")
    _git(tmp_path, "checkout", "-q", "main")
    m1 = _commit(tmp_path, "m1")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", m1)
    return tmp_path


def _accepted_ahead(repo: Path) -> tuple[int, set[int]]:
    from scripts.doc_metrics import _accepted, _branch_distance_at

    measured = _branch_distance_at(repo, "HEAD")["commits_ahead"]
    return measured, _accepted("commits_ahead", measured, repo)


def test_a_pull_request_merge_checkout_accepts_the_branchs_previous_distance(repo: Path) -> None:
    # The shape GitHub checks out: first parent main, second parent the branch.
    _git(repo, "checkout", "-q", "--detach", "main")
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "branch")

    measured, accepted = _accepted_ahead(repo)
    assert measured == 3, "b1, b2 and the merge commit are ahead of origin/main"
    assert 2 in accepted, f"the branch tip's distance (2) was not accepted: {sorted(accepted)}"
    assert 0 not in accepted, "main's own distance (0) was accepted as the branch's previous figure"


def test_a_linear_branch_still_uses_its_first_parent(repo: Path) -> None:
    _git(repo, "checkout", "-q", "branch")

    measured, accepted = _accepted_ahead(repo)
    assert measured == 2
    assert accepted == {2, 1}


def test_main_merged_into_the_branch_still_uses_the_branch_line(repo: Path) -> None:
    # A merge made ON the branch has the branch as its first parent; HEAD~1 is right there.
    _git(repo, "checkout", "-q", "branch")
    _git(repo, "merge", "-q", "--no-ff", "--no-edit", "main")

    measured, accepted = _accepted_ahead(repo)
    assert measured == 3, "b1, b2 and the merge commit are ahead of origin/main"
    assert accepted == {3, 2}
