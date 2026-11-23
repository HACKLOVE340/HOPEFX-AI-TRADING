# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Acceptance gate A-002 ("Repository and branch confirmed") must measure the repository.

It used to be `os.path.isdir(".git")`: relative to the PROCESS working directory,
and false for a git worktree, where `.git` is a FILE. So the verdict depended on
where the server was started and on whether the checkout was a worktree, not on
whether this is a repository. Both directions are pinned: the check must pass for
a worktree-shaped checkout from any cwd, and must still FAIL with no `.git` at all.
"""

from __future__ import annotations

from pathlib import Path

from ai.redteam import acceptance_gates as gates


def test_a_git_file_checkout_passes_from_any_working_directory(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # NOT the repository
    assert gates._check_git_repo(repo) is True


def test_a_git_directory_checkout_passes(tmp_path):
    (tmp_path / ".git").mkdir()
    assert gates._check_git_repo(tmp_path) is True


def test_no_git_entry_still_fails(tmp_path, monkeypatch):
    """The injection: the check can still say no."""
    monkeypatch.chdir(tmp_path)
    assert gates._check_git_repo(tmp_path) is False


def test_the_default_root_is_this_repository_not_the_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no .git here
    assert gates._check_git_repo() is (Path(gates.__file__).resolve().parents[2] / ".git").exists()
    assert (Path(gates.__file__).resolve().parents[2] / ".git").exists(), "harness is live"


def test_the_verifier_reports_all_ten_gates_and_a002_decides_gate_a(monkeypatch):
    """End to end through the verifier: A-002 reaches the verdict, both ways."""
    report = gates.AcceptanceGateVerifier().verify()
    assert {v.gate for v in report.verdicts} == set("ABCDEFGHIJ")
    gate_a = next(v for v in report.verdicts if v.gate == "A")
    a002 = next(c for c in gate_a.checks if c.check_id == "A-002")
    assert a002.passed is True, "this checkout is a repository (a file or a directory)"

    # Injection: with no repository the SAME verifier must fail gate A and the report.
    monkeypatch.setattr(gates, "_check_git_repo", lambda: False)
    failing = gates.AcceptanceGateVerifier().verify()
    gate_a = next(v for v in failing.verdicts if v.gate == "A")
    assert gate_a.passed is False
    assert next(c for c in gate_a.checks if c.check_id == "A-002").passed is False
    assert failing.all_passed is False
