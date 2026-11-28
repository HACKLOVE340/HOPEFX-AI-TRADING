"""Tests that run git in a temp directory must never act on the REAL repository.

git exports ``GIT_DIR`` / ``GIT_INDEX_FILE`` to a hook, the pre-commit coverage
gate starts pytest from that hook, and ``GIT_DIR`` wins over ``cwd``: a test's
``git init`` + ``git add -A`` + ``git commit`` in ``tmp_path`` then rewrote the
index and history of whatever repository was committing (a worktree index was
emptied: 6,958 files staged for deletion).

Every reproduction here points the variables at a THROWAWAY sandbox repository
created under ``tmp_path`` — never at the repository the suite runs from.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import git_env

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env=_clean_env(), capture_output=True, text=True, check=False)
    return done.stdout.strip()


def _make_sandbox(root: Path) -> Path:
    sandbox = root / "sandbox"
    sandbox.mkdir()
    _git(sandbox, "init", "-q", ".")
    _git(sandbox, "config", "user.email", "sandbox@example.invalid")
    _git(sandbox, "config", "user.name", "sandbox")
    (sandbox / "a.txt").write_text("a", encoding="utf-8")
    (sandbox / "b.txt").write_text("b", encoding="utf-8")
    _git(sandbox, "add", "-A")
    _git(sandbox, "commit", "-qm", "base")
    return sandbox


def _snapshot(sandbox: Path) -> tuple[str, str, str, str]:
    return (
        _git(sandbox, "ls-files"),
        _git(sandbox, "log", "--oneline"),
        _git(sandbox, "config", "--local", "--list"),
        _git(sandbox, "status", "--porcelain"),
    )


def _hook_env(sandbox: Path) -> dict[str, str]:
    """What git exports to a pre-commit hook, aimed at the sandbox."""
    return {
        **_clean_env(),
        "GIT_DIR": str(sandbox / ".git"),
        "GIT_INDEX_FILE": str(sandbox / ".git" / "index"),
    }


_BUILD_A_REPO = """
import subprocess, sys, tempfile, pathlib
d = pathlib.Path(tempfile.mkdtemp())
(d / "new.txt").write_text("x")
run = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True)
run("init", "-q")
run("config", "user.email", "t@example.invalid")
run("config", "user.name", "t")
run("add", "-A")
run("commit", "-qm", "fixture")
"""


def test_the_suite_environment_carries_no_repository_local_git_variable() -> None:
    """Guard: ``tests/conftest.py`` must have scrubbed the session before any test ran."""
    leaked = git_env.present_in(os.environ)
    assert not leaked, (
        f"the test environment still carries {leaked}; a test that runs git in a temp directory "
        "would act on the repository git started this process in (see scripts/git_env.py)"
    )


def test_the_variable_list_comes_from_git_itself() -> None:
    names = set(git_env.local_env_vars())
    done = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], env=_clean_env(), capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    reported = {line.strip() for line in done.stdout.splitlines() if line.strip()}
    assert reported, "git reported no repository-local variables, so the comparison would prove nothing"
    assert reported <= names
    for must in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX"):
        assert must in names


def test_the_lineage_module_scrubs_only_variables_git_calls_repository_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`ml/experiment_lineage.py` carries its own short list (production must not import `scripts`)."""
    from ml import experiment_lineage as lineage

    monkeypatch.setenv("GIT_DIR", "/nonexistent")
    assert set(lineage._REPO_LOCATING_ENV) <= set(git_env.local_env_vars())
    assert {"GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"} <= set(lineage._REPO_LOCATING_ENV)
    assert "GIT_DIR" not in lineage._git_env()


def test_scrubbed_env_drops_locators_and_keeps_identity() -> None:
    base = {
        "GIT_DIR": "/x",
        "GIT_INDEX_FILE": "/x/index",
        "GIT_WORK_TREE": "/x",
        "GIT_COMMON_DIR": "/x",
        "GIT_NAMESPACE": "n",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.bare",
        "GIT_CONFIG_VALUE_0": "true",
        "GIT_AUTHOR_NAME": "kept",
        "GIT_CEILING_DIRECTORIES": "/kept",
        "PATH": "/usr/bin",
    }
    env = git_env.scrubbed_env(base)
    assert env == {"GIT_AUTHOR_NAME": "kept", "GIT_CEILING_DIRECTORIES": "/kept", "PATH": "/usr/bin"}
    assert base["GIT_DIR"] == "/x", "scrubbed_env must copy, not mutate its input"


def test_a_child_that_scrubs_cannot_touch_the_repository_named_by_GIT_DIR(tmp_path: Path) -> None:
    sandbox = _make_sandbox(tmp_path)
    before = _snapshot(sandbox)
    code = "from scripts import git_env\ngit_env.scrub_os_environ()\n" + _BUILD_A_REPO
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO, env=_hook_env(sandbox), capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    assert _snapshot(sandbox) == before


def test_without_the_scrub_GIT_DIR_wins_over_cwd(tmp_path: Path) -> None:
    """Positive control: the same child, unscrubbed, DOES rewrite the sandbox.

    Without this the test above could pass because the child never ran git at all.
    """
    sandbox = _make_sandbox(tmp_path)
    before = _snapshot(sandbox)
    done = subprocess.run(
        [sys.executable, "-c", _BUILD_A_REPO],
        cwd=REPO,
        env=_hook_env(sandbox),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    after = _snapshot(sandbox)
    assert after != before
    assert "fixture" in after[1], "the unscrubbed child's commit landed in the sandbox repository"
    assert after[0].split() == ["new.txt"], "and its index replaced the sandbox's"


def test_pre_commit_coverage_starts_pytest_without_the_hooks_git_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The coverage gate is where the variables arrive from; it must not forward them."""
    from scripts import pre_commit_coverage as gate

    monkeypatch.setenv("GIT_DIR", str(tmp_path / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "index"))
    seen: dict[str, dict[str, str]] = {}

    def fake_run(cmd, **kwargs):
        seen["env"] = dict(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(gate.subprocess, "run", fake_run)
    try:
        gate._run_coverage(Path("risk/manager.py"), [Path("tests/unit/test_nothing.py")])
    except Exception:
        pass
    assert "env" in seen, "the gate never launched a child, so this test proved nothing"
    assert git_env.present_in(seen["env"]) == []
    assert seen["env"]["CI_FAST"] == "1"


@pytest.mark.parametrize(
    "node",
    [
        "tests/unit/test_repo_scan_git_tracked_only.py",
        "tests/unit/test_experiment_lineage.py",
        "tests/unit/test_doc_metrics.py::TestAnUnmeasurableFigureIsReportedNotSkipped::test_a_repository_without_origin_main_measures_nothing",
    ],
)
def test_repo_building_tests_are_safe_even_when_conftest_is_not_loaded(node: str, tmp_path: Path) -> None:
    """``--noconftest`` runs get no session scrub, so each test must protect itself."""
    sandbox = _make_sandbox(tmp_path)
    before = _snapshot(sandbox)
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--noconftest", "-q", "-x", "-p", "no:cacheprovider", "--timeout=300", node],
        cwd=REPO,
        env=_hook_env(sandbox),
        capture_output=True,
        text=True,
        check=False,
    )
    assert _snapshot(sandbox) == before, f"{node} modified the repository named by GIT_DIR\n{done.stdout[-800:]}"
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-500:]
