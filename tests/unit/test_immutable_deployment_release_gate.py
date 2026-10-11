"""Regression tests for the immutable, evidence-gated deployment path."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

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
