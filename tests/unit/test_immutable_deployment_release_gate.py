"""Regression tests for the immutable, evidence-gated deployment path."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
SCRIPT = ROOT / "deployments" / "deploy.sh"


def test_manual_dispatch_requires_verified_commit_and_run_inputs() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text
    assert "verified_commit:" in text and "verified_run_id:" in text
    assert text.count("required: true") >= 2
    assert "github.event.inputs.verified_commit != ''" in text
    assert "github.event.inputs.verified_run_id != ''" in text


def test_every_release_proves_successful_ci_run_and_matching_main_sha() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    for marker in ("actions/runs/", "conclusion", '== "success"', "head_sha", '== \"$DEPLOY_COMMIT\"', '== "main"'):
        assert marker in text, f"release evidence check missing: {marker}"
    assert "git reset --hard origin/main" not in text
    assert "git cat-file -e \"${DEPLOY_COMMIT}^{commit}\"" in text
    assert 'test "$(git rev-parse HEAD)" = "$DEPLOY_COMMIT"' in text


def test_deploy_script_records_digests_and_rolls_back_without_rebuild() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    for marker in (
        "image-digests.tsv",
        "sha256:",
        "known-good",
        "rollback_known_good",
        "--no-build",
        "compose_sha256",
        "wait_for_health",
    ):
        assert marker in text, f"immutable rollback control missing: {marker}"
    assert "docker image prune" not in text, "pruning could destroy rollback image material"


def test_invalid_commit_is_refused_before_any_candidate_deploy(tmp_path: Path) -> None:
    """Negative control: malformed release input cannot reach compose up."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "docker").write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = compose ] && [ \"$2\" = version ]; then exit 0; fi\n"
        "echo compose-must-not-run >&2; exit 99\n",
        encoding="utf-8",
    )
    (fake_bin / "docker").chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}:{env['PATH']}"
    env["DEPLOY_COMMIT"] = "not-a-commit"
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "40-character SHA" in result.stderr + result.stdout
    assert "compose-must-not-run" not in result.stderr


def test_workflow_preserves_server_drift_before_destructive_checkout() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "git diff --binary HEAD" in text
    assert "git ls-files --others --exclude-standard -z" in text
    assert "tracked.patch" in text and "untracked.tar.gz" in text
    assert "git clean -fd" in text
    assert "preserved server drift" in text


def _remote_script() -> str:
    """The shell the deploy job runs on the server, as shipped."""
    spec: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for step in spec["jobs"]["deploy"]["steps"]:
        script = step.get("with", {}).get("script")
        if script:
            return str(script)
    raise AssertionError("the deploy job has no remote script step")


def test_the_remote_deploy_script_parses(tmp_path: Path) -> None:
    """A step that cannot parse is a deployment path that cannot run.

    Measured 2026-10-13, before the fix: the drift-preservation block closed an
    `if` with `}` instead of `fi`, and `bash -n` on the shipped script reported
    `syntax error near unexpected token '}'` at line 24. Every other check in this
    file passed while the thing the step actually does could never execute, which
    is why this assertion exists: the workflow was read as YAML, not as shell.
    """
    script = _remote_script()
    path = tmp_path / "remote.sh"
    path.write_text(script, encoding="utf-8")

    parsed = subprocess.run(  # nosec B603 — fixed argument list, no shell
        ["bash", "-n", str(path)], capture_output=True, text=True, check=False
    )
    assert parsed.returncode == 0, f"the remote deploy script does not parse:\n{parsed.stderr}"

    # The injected defect: the exact mismatch that shipped. If this check cannot
    # see it, the check above proves nothing about the file it reads.
    lines = script.splitlines()
    for index, line in enumerate(lines[:-1]):
        if line.strip() == "fi" and "git ls-files --others" in lines[index + 1]:
            lines[index] = f"{line[: len(line) - len(line.lstrip())]}}}"
            break
    else:
        raise AssertionError("could not find the `if` that closed with `fi` — the drift block moved")
    broken = "\n".join(lines)
    assert broken != script, "the negative-control mutation did not apply"
    path.write_text(broken, encoding="utf-8")
    rejected = subprocess.run(  # nosec B603 — fixed argument list, no shell
        ["bash", "-n", str(path)], capture_output=True, text=True, check=False
    )
    assert rejected.returncode != 0, "a remote script that does not parse was accepted"
