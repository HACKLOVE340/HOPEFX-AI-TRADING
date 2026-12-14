"""The CI pre-commit job checks the files a change touches, not the whole repository.

With the action's default ``--all-files`` the job met findings in files no change
had touched (end-of-file, ruff, ruff format, detect-secrets), never finished inside
its timeout and was cancelled on every run (#441, 2026-12-13). The owner fixes old
findings gradually (docs/RUFF_DEBT.json and its ratchet), so the job now runs every
hook on ``--from-ref <base> --to-ref HEAD``, as a developer's commit does. The base
step must refuse to guess when it cannot name a real commit.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ZERO = "0" * 40


def _job() -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]["pre-commit"]


def _step(name: str) -> dict:
    return next(s for s in _job()["steps"] if s.get("name") == name)


def test_the_hooks_run_on_the_changed_range_not_all_files():
    run = _step("Run pre-commit hooks")
    assert run["uses"].startswith("pre-commit/action@")
    args = run["with"]["extra_args"]
    assert args == "--from-ref ${{ steps.range.outputs.from }} --to-ref HEAD"
    assert "--all-files" not in args


def test_checkout_has_the_history_the_range_needs():
    checkout = next(s for s in _job()["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0


def test_no_hook_is_skipped_in_ci():
    env = _step("Run pre-commit hooks").get("env", {})
    assert "SKIP" not in env
    assert "SKIP" not in (_job().get("env") or {})


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "ci@example.invalid")
    git("config", "user.name", "ci")
    shas = []
    for i in range(3):
        (tmp_path / f"f{i}.txt").write_text(str(i))
        git("add", ".")
        git("commit", "-q", "-m", f"c{i}")
        shas.append(git("rev-parse", "HEAD"))
    return tmp_path, shas


def _choose(cwd: Path, event: str, pr_base: str = "", before: str = "") -> tuple[int, str]:
    script = _step("Choose the commits whose changed files the hooks check")["run"]
    out = cwd / "gh_output"
    out.write_text("")
    env = dict(os.environ, EVENT=event, PR_BASE=pr_base, PUSH_BEFORE=before, GITHUB_OUTPUT=str(out))
    proc = subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=env, capture_output=True, text=True, check=False)
    return proc.returncode, out.read_text().strip()


def test_a_pull_request_diffs_against_its_base(repo):
    cwd, shas = repo
    assert _choose(cwd, "pull_request", pr_base=shas[0]) == (0, f"from={shas[0]}")


def test_a_push_diffs_against_the_commit_before_it(repo):
    cwd, shas = repo
    assert _choose(cwd, "push", before=shas[0]) == (0, f"from={shas[0]}")


@pytest.mark.parametrize("before", [ZERO, "deadbeef", "f" * 40])
def test_a_push_with_no_usable_before_uses_the_parent(repo, before):
    cwd, shas = repo
    assert _choose(cwd, "push", before=before) == (0, f"from={shas[1]}")


@pytest.mark.parametrize("pr_base", ["", "not-a-sha", "e" * 40])
def test_an_unusable_pull_request_base_is_refused(repo, pr_base):
    cwd, _ = repo
    code, out = _choose(cwd, "pull_request", pr_base=pr_base)
    assert code != 0 and out == ""
