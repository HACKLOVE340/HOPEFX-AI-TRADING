"""Verify the immutable CI evidence required before a VPS deployment.

This module deliberately uses only the Python standard library so the deploy
workflow does not trust a package install or shell JSON parsing.  It validates
both the Actions run and the repository commit through separate GitHub API
resources.  Manual dispatches additionally have to name a non-expired,
run-bound ``ci-deployment-evidence`` artifact and its API-reported digest.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_ID_RE = re.compile(r"^[1-9][0-9]*$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_EXPECTED_WORKFLOW = "CI"
_EXPECTED_BRANCH = "main"
_EXPECTED_ARTIFACT = "ci-deployment-evidence"


class VerificationError(RuntimeError):
    """A safe, operator-facing reason why deployment evidence was refused."""


@dataclass(frozen=True)
class Evidence:
    run_id: str
    commit: str
    artifact_id: str | None
    artifact_digest: str | None


class GitHubApi:
    """Small read-only GitHub API client with deliberately safe errors."""

    def __init__(self, api_url: str, repository: str, token: str) -> None:
        parsed = urlparse(api_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment:
            raise VerificationError("GITHUB_API_URL must be an HTTPS origin")
        if not _REPOSITORY_RE.fullmatch(repository):
            raise VerificationError("GITHUB_REPOSITORY is malformed")
        if not token:
            raise VerificationError("GitHub API token is unavailable")
        self.base_url = api_url.rstrip("/") + "/"
        self.repository = repository
        self.token = token

    def get(self, path: str) -> dict[str, Any]:
        if not path.startswith("/") or "#" in path:
            raise VerificationError("internal API path is invalid")
        url = urljoin(self.base_url, path.lstrip("/"))
        request = Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "hopefx-deploy-evidence-verifier/1",
            },
            method="GET",
        )
        try:
            with urlopen(request, timeout=20) as response:  # nosec B310 - HTTPS is enforced above
                payload = json.loads(response.read())
        except HTTPError as exc:
            # Never print the response body: GitHub error bodies can echo input
            # or contain details that are not useful to a deployment operator.
            raise VerificationError(f"GitHub API refused GET {path} (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise VerificationError(f"GitHub API GET {path} failed: {type(exc).__name__}") from None
        except (ValueError, json.JSONDecodeError):
            raise VerificationError(f"GitHub API returned invalid JSON for GET {path}") from None
        if not isinstance(payload, dict):
            raise VerificationError(f"GitHub API returned a non-object for GET {path}")
        return payload

    def resource(self, suffix: str) -> str:
        return f"/repos/{self.repository}{suffix}"


def _require_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise VerificationError(f"GitHub API field {field} is missing or malformed")
    return value


def _require_equal(actual: Any, expected: object, field: str) -> None:
    if actual != expected:
        raise VerificationError(f"GitHub API {field} does not match the requested evidence")


def verify_deployment_evidence(
    client: GitHubApi,
    *,
    commit: str,
    run_id: str,
    artifact_id: str | None = None,
    artifact_digest: str | None = None,
) -> Evidence:
    """Verify run, jobs, commit, and (for manual dispatch) artifact identity."""
    if not _SHA_RE.fullmatch(commit):
        raise VerificationError("requested commit must be a lowercase 40-character SHA")
    if not _ID_RE.fullmatch(run_id):
        raise VerificationError("verified Actions run id must be a positive integer")
    manual_artifact = artifact_id is not None or artifact_digest is not None
    if manual_artifact:
        if artifact_id is None or not _ID_RE.fullmatch(artifact_id):
            raise VerificationError("manual deployment requires a positive artifact id")
        if artifact_digest is None or not _DIGEST_RE.fullmatch(artifact_digest):
            raise VerificationError("manual deployment requires a valid SHA-256 artifact digest")

    run = client.get(client.resource(f"/actions/runs/{run_id}"))
    _require_equal(run.get("name"), _EXPECTED_WORKFLOW, "workflow name")
    _require_equal(run.get("status"), "completed", "workflow status")
    _require_equal(run.get("conclusion"), "success", "workflow conclusion")
    _require_equal(run.get("event"), "push", "workflow event")
    _require_equal(run.get("head_branch"), _EXPECTED_BRANCH, "workflow branch")
    _require_equal(run.get("head_sha"), commit, "workflow commit")
    repository = run.get("repository")
    if not isinstance(repository, dict):
        raise VerificationError("GitHub API run repository is missing")
    _require_equal(repository.get("full_name"), client.repository, "workflow repository")
    head_repository = run.get("head_repository")
    if not isinstance(head_repository, dict):
        raise VerificationError("GitHub API run head repository is missing")
    _require_equal(head_repository.get("full_name"), client.repository, "workflow head repository")

    jobs = client.get(client.resource(f"/actions/runs/{run_id}/jobs?per_page=100"))
    job_rows = jobs.get("jobs")
    if not isinstance(job_rows, list) or not job_rows:
        raise VerificationError("successful CI run has no verifiable jobs")
    if jobs.get("total_count") != len(job_rows):
        raise VerificationError("CI run has more than one API page of jobs")
    for job in job_rows:
        if not isinstance(job, dict):
            raise VerificationError("CI run contains a malformed job record")
        if job.get("status") != "completed" or job.get("conclusion") != "success":
            raise VerificationError("CI run contains an incomplete or unsuccessful job")

    commit_payload = client.get(client.resource(f"/commits/{commit}"))
    _require_equal(commit_payload.get("sha"), commit, "commit API SHA")
    commit_object = commit_payload.get("commit")
    if not isinstance(commit_object, dict) or not isinstance(commit_object.get("tree"), dict):
        raise VerificationError("commit API response has no verifiable commit object")

    if not manual_artifact:
        return Evidence(run_id, commit, None, None)
    if artifact_id is None or artifact_digest is None:
        raise VerificationError("manual deployment requires both artifact identity fields")

    artifact = client.get(f"/repos/{client.repository}/actions/artifacts/{artifact_id}")
    _require_equal(artifact.get("id"), int(artifact_id), "artifact id")
    _require_equal(artifact.get("name"), _EXPECTED_ARTIFACT, "artifact name")
    artifact_run = artifact.get("workflow_run")
    if not isinstance(artifact_run, dict):
        raise VerificationError("deployment evidence artifact has no workflow run")
    _require_equal(artifact_run.get("id"), int(run_id), "artifact workflow run")
    if artifact.get("expired") is not False:
        raise VerificationError("deployment evidence artifact is expired or has no expiry status")
    if not isinstance(artifact.get("size_in_bytes"), int) or artifact["size_in_bytes"] <= 0:
        raise VerificationError("deployment evidence artifact is empty")
    _require_equal(artifact.get("digest"), artifact_digest, "artifact digest")
    return Evidence(run_id, commit, artifact_id, artifact_digest)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--artifact-id")
    parser.add_argument("--artifact-digest")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        client = GitHubApi(args.api_url, args.repository, os.environ.get("GH_TOKEN", ""))
        evidence = verify_deployment_evidence(
            client,
            commit=args.commit,
            run_id=args.run_id,
            artifact_id=args.artifact_id,
            artifact_digest=args.artifact_digest,
        )
    except VerificationError as exc:
        print(f"deployment evidence refused: {exc}", file=sys.stderr)
        return 1
    artifact = f" artifact {evidence.artifact_id}" if evidence.artifact_id else ""
    print(f"verified successful CI run {evidence.run_id} for {evidence.commit}{artifact}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
