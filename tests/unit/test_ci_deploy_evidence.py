"""Negative proof for the manual deployment authorization gate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.ci.verify_deploy_evidence import (
    GitHubApi,
    VerificationError,
    verify_deployment_evidence,
)

pytestmark = pytest.mark.unit

COMMIT = "a" * 40
RUN_ID = "12345"
ARTIFACT_ID = "67890"
DIGEST = "sha256:" + "b" * 64
REPOSITORY = "HACKLOVE340/HOPEFX-AI-TRADING"
WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml"


def _payloads(**overrides: Any) -> dict[str, dict[str, Any]]:
    run = {
        "name": "CI",
        "status": "completed",
        "conclusion": "success",
        "event": "push",
        "head_branch": "main",
        "head_sha": COMMIT,
        "repository": {"full_name": REPOSITORY},
        "head_repository": {"full_name": REPOSITORY},
    }
    jobs = {"total_count": 1, "jobs": [{"status": "completed", "conclusion": "success"}]}
    commit = {"sha": COMMIT, "commit": {"tree": {"sha": "c" * 40}}}
    artifact = {
        "id": int(ARTIFACT_ID),
        "name": "ci-deployment-evidence",
        "workflow_run": {"id": int(RUN_ID)},
        "expired": False,
        "size_in_bytes": 128,
        "digest": DIGEST,
    }
    payloads = {"run": run, "jobs": jobs, "commit": commit, "artifact": artifact}
    payloads.update(overrides)
    return payloads


class FakeGitHubApi:
    repository = REPOSITORY

    def __init__(self, payloads: dict[str, dict[str, Any]]) -> None:
        self.payloads = payloads
        self.paths: list[str] = []

    def resource(self, suffix: str) -> str:
        return f"/repos/{REPOSITORY}{suffix}"

    def get(self, path: str) -> dict[str, Any]:
        self.paths.append(path)
        if path.endswith(f"/actions/runs/{RUN_ID}"):
            return self.payloads["run"]
        if path.endswith(f"/actions/runs/{RUN_ID}/jobs?per_page=100"):
            return self.payloads["jobs"]
        if path.endswith(f"/commits/{COMMIT}"):
            return self.payloads["commit"]
        if path.endswith(f"/actions/artifacts/{ARTIFACT_ID}"):
            return self.payloads["artifact"]
        raise AssertionError(f"unexpected API path: {path}")


def _verify(payloads: dict[str, dict[str, Any]] | None = None, **kwargs: Any) -> None:
    client = FakeGitHubApi(payloads or _payloads())
    verify_deployment_evidence(
        client,
        commit=kwargs.pop("commit", COMMIT),
        run_id=kwargs.pop("run_id", RUN_ID),
        artifact_id=kwargs.pop("artifact_id", ARTIFACT_ID),
        artifact_digest=kwargs.pop("artifact_digest", DIGEST),
    )


def test_valid_manual_evidence_requires_all_four_api_resources() -> None:
    client = FakeGitHubApi(_payloads())
    evidence = verify_deployment_evidence(
        client,
        commit=COMMIT,
        run_id=RUN_ID,
        artifact_id=ARTIFACT_ID,
        artifact_digest=DIGEST,
    )
    assert evidence.artifact_id == ARTIFACT_ID
    assert client.paths == [
        f"/repos/{REPOSITORY}/actions/runs/{RUN_ID}",
        f"/repos/{REPOSITORY}/actions/runs/{RUN_ID}/jobs?per_page=100",
        f"/repos/{REPOSITORY}/commits/{COMMIT}",
        f"/repos/{REPOSITORY}/actions/artifacts/{ARTIFACT_ID}",
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("commit", "not-a-sha"),
        ("commit", "A" * 40),
        ("run_id", "0"),
        ("run_id", "12x"),
        ("artifact_id", "-1"),
        ("artifact_digest", "sha256:short"),
    ],
)
def test_malformed_manual_inputs_fail_closed(field: str, value: str) -> None:
    with pytest.raises(VerificationError):
        _verify(**{field: value})


@pytest.mark.parametrize(
    "mutation",
    [
        lambda p: p["run"].update({"conclusion": "failure"}),
        lambda p: p["run"].update({"status": "in_progress"}),
        lambda p: p["run"].update({"event": "workflow_dispatch"}),
        lambda p: p["run"].update({"head_branch": "release"}),
        lambda p: p["run"].update({"head_sha": "d" * 40}),
        lambda p: p["run"]["repository"].update({"full_name": "attacker/other"}),
        lambda p: p["run"]["head_repository"].update({"full_name": "attacker/other"}),
        lambda p: p["jobs"]["jobs"][0].update({"conclusion": "skipped"}),
        lambda p: p["commit"].update({"sha": "e" * 40}),
        lambda p: p["artifact"].update({"expired": True}),
        lambda p: p["artifact"].update({"workflow_run": {"id": 99999}}),
        lambda p: p["artifact"].update({"digest": "sha256:" + "f" * 64}),
        lambda p: p["artifact"].update({"size_in_bytes": 0}),
        lambda p: p["artifact"].update({"name": "untrusted-upload"}),
    ],
)
def test_mismatched_or_unsuccessful_api_evidence_fails_closed(mutation: Any) -> None:
    payloads = _payloads()
    mutation(payloads)
    with pytest.raises(VerificationError):
        _verify(payloads)


def test_automatic_workflow_run_still_checks_run_jobs_and_commit_without_manual_artifact() -> None:
    client = FakeGitHubApi(_payloads())
    evidence = verify_deployment_evidence(client, commit=COMMIT, run_id=RUN_ID)
    assert evidence.artifact_id is None
    assert all("artifact" not in path for path in client.paths)


def test_artifact_fields_cannot_be_supplied_partially() -> None:
    with pytest.raises(VerificationError, match="artifact digest"):
        _verify(artifact_digest=None)
    with pytest.raises(VerificationError, match="artifact id"):
        _verify(artifact_id=None)


def test_api_client_rejects_non_https_and_malformed_repository() -> None:
    with pytest.raises(VerificationError, match="HTTPS"):
        GitHubApi("http://api.github.test", REPOSITORY, "token")
    with pytest.raises(VerificationError, match="GITHUB_REPOSITORY"):
        GitHubApi("https://api.github.test", "not/a/repository/shape", "token")


def test_manual_dispatch_requires_artifact_inputs_and_protected_environment() -> None:
    spec = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    triggers = spec.get("on", spec.get(True, {}))
    inputs = triggers["workflow_dispatch"]["inputs"]
    for name in ("verified_commit", "verified_run_id", "verified_artifact_id", "verified_artifact_digest"):
        assert inputs[name]["required"] is True
    assert spec["permissions"] == {"contents": "read", "actions": "read"}
    assert spec["jobs"]["deploy"]["environment"] == "production-deploy"
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "github.event.inputs.verified_artifact_id != ''" in text
    assert "github.event.inputs.verified_artifact_digest != ''" in text
