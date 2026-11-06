from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ai.job_runner_client import (
    ALLOWLIST_SHA256,
    FIXTURE_SHA256,
    KIT_DEFINITIONS,
    KIT_JOB_TYPES,
    RunnerClient,
    RunnerJobRequest,
    SOURCE_REPOSITORY,
    SOURCE_REVISION,
    SOURCE_TREE_SHA256,
    trust_root,
)

pytestmark = pytest.mark.integration
RUNNER_ROOT = Path(os.getenv("HOPEFX_RUNNER_REPO", str(Path(__file__).resolve().parents[2].parent / "runner")))
TEST_BUILD_COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(autouse=True)
def matching_test_build_pins(monkeypatch):
    commit = os.getenv("RUNNER_BUILD_COMMIT", TEST_BUILD_COMMIT)
    expected = os.getenv("AI_JOB_RUNNER_EXPECTED_COMMIT", commit)
    assert expected == commit, "Hub and runner test environments must pin the same exact build commit"
    monkeypatch.setenv("RUNNER_BUILD_COMMIT", commit)
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", expected)


def _allowlist_source() -> tuple[Path, dict[str, Any]]:
    """Read the actual checked-in runner allowlist; absence in a present checkout fails."""
    candidates = []
    for path in RUNNER_ROOT.rglob("*.json"):
        if ".git" in path.parts:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and isinstance(data.get("kits"), list) and isinstance(data.get("source"), dict):
            candidates.append((path, data))
    assert len(candidates) == 1, f"expected one checked-in runner allowlist with source/kits, found {len(candidates)}"
    return candidates[0]


def _signed(client: RunnerClient, request: RunnerJobRequest) -> dict[str, Any]:
    return client._signed(request)


def _resign(payload: dict[str, Any], secret: str) -> dict[str, Any]:
    unsigned = dict(payload)
    unsigned.pop("signature", None)
    signature = hmac.new(
        secret.encode(),
        json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode(),
        hashlib.sha256,
    ).hexdigest()
    return {**unsigned, "signature": signature}


@pytest.fixture
def runner_manifest_module():
    if not RUNNER_ROOT.is_dir():
        pytest.skip("sibling job-runner checkout is genuinely absent")
    sys.path.insert(0, str(RUNNER_ROOT))
    try:
        yield importlib.import_module("runner.manifest")
    finally:
        sys.path.remove(str(RUNNER_ROOT))
        for module_name in tuple(sys.modules):
            if module_name == "runner" or module_name.startswith("runner."):
                sys.modules.pop(module_name, None)


@pytest.mark.skipif(not RUNNER_ROOT.is_dir(), reason="sibling job-runner checkout is genuinely absent")
def test_hub_signed_v2_payloads_validate_against_runner_manifest_and_allowlist(
    runner_manifest_module,
) -> None:
    secret = "cross-repository-test-secret"
    hub_client = RunnerClient(base_url="http://runner.invalid", secret=secret)
    allowlist_path, allowlist = _allowlist_source()
    canonical_allowlist_hash = hashlib.sha256(
        json.dumps(allowlist, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert canonical_allowlist_hash == ALLOWLIST_SHA256, f"runner allowlist digest changed: {allowlist_path}"
    registry = importlib.import_module("runner.kit_registry")
    kit_runtime = importlib.import_module("runner.kit_runtime")
    assert trust_root()["allowlist_sha256"] == canonical_allowlist_hash
    assert trust_root()["runner_commit"] == os.environ["RUNNER_BUILD_COMMIT"]
    assert allowlist["source"] == {
        "repository": SOURCE_REPOSITORY,
        "revision": SOURCE_REVISION,
        "tree_sha256": SOURCE_TREE_SHA256,
    }
    allowed = {row["job_type"]: row for row in allowlist["kits"]}
    for job_type in KIT_JOB_TYPES:
        hub_payload = _signed(
            hub_client,
            RunnerJobRequest(
                job_type=job_type,
                approval_ref="owner-approval-2026-10-15",
                requested_by="control-plane-admin",
            ),
        )
        kit = hub_payload["execution_kit"]
        row = allowed[job_type]
        assert kit["kit_id"] == row["kit_id"] == KIT_DEFINITIONS[job_type]["kit_id"]
        assert kit["handler_sha256"] == row["handler_sha256"]
        assert kit["contract_sha256"] == row["contract_sha256"]
        assert kit["artifact_name"] == row["artifact_name"]
        parsed = runner_manifest_module.JobManifest.model_validate(hub_payload)
        valid, _ = parsed.verify(secret)
        assert valid is True
        entry, fixture, blobs, normalized_digest = registry.validate_adapter_policy(job_type, hub_payload["parameters"])
        result, artifact = kit_runtime.verified_handler(job_type, blobs)(hub_payload["parameters"], fixture)
        assert entry["kit_id"] == kit["kit_id"]
        assert normalized_digest == FIXTURE_SHA256
        assert result["provenance"]["snapshot_digest_sha256"] == hub_payload["snapshot"]["sha256"] == normalized_digest
        assert json.loads(artifact) == result
        assert artifact == kit_runtime.verified_handler(job_type, blobs)(hub_payload["parameters"], fixture)[1]

        for field in (
            "manifest_version",
            "trust_root",
            "runner_commit",
            "execution_kit",
            "snapshot",
            "approval_scope_sha256",
            "parameters",
            "resources",
        ):
            tampered = json.loads(json.dumps(hub_payload))
            if field == "manifest_version":
                tampered[field] = 1
            elif field == "trust_root":
                tampered[field]["allowlist_sha256"] = "0" * 64
            elif field == "runner_commit":
                tampered["trust_root"]["runner_commit"] = "f" * 40
            elif field == "execution_kit":
                tampered[field]["handler_sha256"] = "0" * 64
            elif field == "snapshot":
                tampered[field]["sha256"] = "0" * 64
            elif field == "approval_scope_sha256":
                tampered[field] = "0" * 64
            elif field == "parameters":
                tampered[field]["parameters"] = {"runs": 201, "seed": 42}
            else:
                tampered[field]["timeout_seconds"] += 1
            tampered_manifest = runner_manifest_module.JobManifest.model_validate(tampered)
            assert tampered_manifest.verify(secret)[0] is False, f"HMAC did not bind v2 field {field}"

        changed_signature = dict(hub_payload)
        changed_signature["execution_kit"] = {**kit, "kit_id": "other-kit:v1"}
        assert runner_manifest_module.JobManifest.model_validate(changed_signature).verify(secret)[0] is False

        # Re-signing a changed scope proves the runner checks scope integrity,
        # rather than this negative branch only exercising HMAC verification.
        bad_scope = _resign({**hub_payload, "approval_scope_sha256": "0" * 64}, secret)
        assert runner_manifest_module.JobManifest.model_validate(bad_scope).verify(secret)[0] is False

        wrong_build = json.loads(json.dumps(hub_payload))
        wrong_build["trust_root"]["runner_commit"] = "f" * 40
        scope_keys = (
            "job_type",
            "requested_by",
            "approval_ref",
            "trust_root",
            "execution_kit",
            "snapshot",
            "parameters",
            "resources",
            "expires_at",
        )
        wrong_build["approval_scope_sha256"] = hashlib.sha256(
            json.dumps({key: wrong_build[key] for key in scope_keys}, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        assert (
            runner_manifest_module.JobManifest.model_validate(_resign(wrong_build, secret)).verify(secret)[0] is False
        )

        wrong_mapping = dict(hub_payload)
        wrong_family = "report" if job_type != "report" else "backtest"
        wrong_mapping["execution_kit"] = {
            **kit,
            "kit_id": KIT_DEFINITIONS[wrong_family]["kit_id"],
            "job_type": wrong_family,
            "handler_sha256": KIT_DEFINITIONS[wrong_family]["handler_sha256"],
            "contract_sha256": KIT_DEFINITIONS[wrong_family]["contract_sha256"],
            "artifact_name": KIT_DEFINITIONS[wrong_family]["artifact_name"],
        }
        wrong_mapping["approval_scope_sha256"] = hashlib.sha256(
            json.dumps(
                {
                    key: wrong_mapping[key]
                    for key in (
                        "job_type",
                        "requested_by",
                        "approval_ref",
                        "trust_root",
                        "execution_kit",
                        "snapshot",
                        "parameters",
                        "resources",
                        "expires_at",
                    )
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        wrong_mapping = _resign(wrong_mapping, secret)
        wrong_manifest = runner_manifest_module.JobManifest.model_validate(wrong_mapping)
        assert wrong_manifest.verify(secret)[0] is False


def test_runner_manifest_keeps_legacy_v1_job_payloads(runner_manifest_module) -> None:
    if not RUNNER_ROOT.is_dir():
        pytest.skip("sibling job-runner checkout is genuinely absent")
    legacy = {
        "job_type": "test_suite",
        "requested_by": "control-plane-admin",
        "approval_ref": "opaque-legacy-ref",
        "created_at": 1,
        "expires_at": 2,
        "nonce": "legacy-control-plane-nonce-1234",
        "environment": "paper",
        "network": "disabled",
        "parameters": {
            "profile": "smoke",
            "dataset_ref": "approved_local_snapshot",
            "strategy_ref": None,
            "years": "8",
            "runs": "200",
        },
        "resources": {
            "timeout_seconds": 900,
            "max_output_bytes": 1_000_000,
            "max_artifact_bytes": 16_000_000,
        },
    }
    signed = _resign(legacy, "cross-repository-test-secret")
    parsed = runner_manifest_module.JobManifest.model_validate(signed)
    assert parsed.job_type == "test_suite"
    assert not any(key in signed for key in ("manifest_version", "trust_root", "execution_kit", "snapshot"))


def test_control_plane_contract_accepts_paper_only_and_refuses_network_opt_in(
    runner_manifest_module,
):
    """Retain the original paper/network negative gate with the now-required kit identity."""
    secret = "cross-repository-test-secret"
    hub = RunnerClient(base_url="http://runner.invalid", secret=secret)
    payload = hub._signed(
        RunnerJobRequest(
            job_type="report",
            approval_ref="opaque-owner-reference",
            requested_by="control-plane-admin",
        )
    )
    signed = runner_manifest_module.JobManifest.model_validate(payload)
    assert signed.verify(secret)[0] is True
    assert signed.model_copy(update={"network": "enabled"}).verify(secret)[0] is False
    assert signed.model_copy(update={"environment": "live"}).verify(secret)[0] is False


@pytest.mark.parametrize("job_type", ("test_suite", "docs_check"))
def test_hub_legacy_v1_signatures_verify_against_real_runner(runner_manifest_module, job_type):
    secret = "cross-repository-test-secret"
    hub = RunnerClient(base_url="http://runner.invalid", secret=secret)
    payload = hub._signed(
        RunnerJobRequest(
            job_type=job_type,
            approval_ref="opaque-legacy-reference",
            requested_by="control-plane-admin",
            profile="standard",
        )
    )
    assert "trust_root" not in payload
    assert runner_manifest_module.JobManifest.model_validate(payload).verify(secret)[0] is True


@pytest.fixture
def isolated_runner_api(tmp_path, monkeypatch):
    """Run the real runner API/worker against copied sources; never write to the sibling checkout."""
    if not RUNNER_ROOT.is_dir():
        pytest.skip("sibling job-runner checkout is genuinely absent")
    root = tmp_path / "runner-copy"
    root.mkdir()
    for directory in ("runner", "jobs", "vendor"):
        shutil.copytree(
            RUNNER_ROOT / directory,
            root / directory,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    monkeypatch.setenv("RUNNER_SHARED_SECRET", "cross-repository-test-secret")
    sys.path.insert(0, str(root))
    try:
        yield importlib.import_module("runner.app"), root
    finally:
        sys.path.remove(str(root))
        for module_name in tuple(sys.modules):
            if module_name == "runner" or module_name.startswith("runner."):
                sys.modules.pop(module_name, None)


@pytest.mark.parametrize("job_type", KIT_JOB_TYPES)
def test_hub_manifest_http_artifact_provenance_matches_normalized_snapshot(isolated_runner_api, job_type):
    app_module, root = isolated_runner_api
    secret = "cross-repository-test-secret"
    hub = RunnerClient(base_url="http://runner.invalid", secret=secret)
    payload = hub._signed(
        RunnerJobRequest(
            job_type=job_type,
            approval_ref="opaque-owner-reference",
            requested_by="control-plane-admin",
        )
    )
    headers = {"X-Runner-Secret": secret}
    with TestClient(app_module.app) as api:
        assert api.get("/v1/catalog").status_code == 401
        catalog = api.get("/v1/catalog", headers=headers)
        assert catalog.status_code == 200
        assert hub._catalog_matches(catalog.json()), catalog.json()
        response = api.post("/v1/jobs", headers=headers, json=payload)
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            status = api.get(f"/v1/jobs/{job_id}", headers=headers)
            assert status.status_code == 200
            record = status.json()
            if record["status"] in {"succeeded", "failed", "refused", "timed_out", "cancelled"}:
                break
            time.sleep(0.05)
        assert record["status"] == "succeeded", record
        assert record["trust_root"] == payload["trust_root"]
        assert record["execution_kit"] == payload["execution_kit"]
        assert record["snapshot"] == payload["snapshot"]
        assert len(record["artifacts"]) == 1
        artifact = record["artifacts"][0]
        assert artifact["name"] == KIT_DEFINITIONS[job_type]["artifact_name"]
        contents = (root / "artifacts" / job_id / artifact["name"]).read_bytes()
        assert hashlib.sha256(contents).hexdigest() == artifact["sha256"]
        result = json.loads(contents)
        assert result["provenance"]["snapshot_digest_sha256"] == payload["snapshot"]["sha256"] == FIXTURE_SHA256
        assert result["output_digest_sha256"] == artifact["output_digest_sha256"]
