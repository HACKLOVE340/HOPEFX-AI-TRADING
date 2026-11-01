from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai.job_runner_client import (
    ALLOWLIST_SHA256,
    FIXTURE_SHA256,
    KIT_DEFINITIONS,
    KIT_JOB_TYPES,
    RunnerClient,
    RunnerJobRequest,
    RunnerJobType,
    SOURCE_TREE_SHA256,
    _canonical_sha256,
    expected_runner_kits,
    local_execution_kits,
    trust_root,
)
from ai.policy import roles as policy
from api.ai_core_jobs import router
from api.auth import TokenPayload, get_current_user

TEST_RUNNER_COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(autouse=True)
def runner_commit_pin(monkeypatch):
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", TEST_RUNNER_COMMIT)


def _live_catalog():
    return {
        "trust_root": {**trust_root(), "runner_commit": TEST_RUNNER_COMMIT},
        "execution_kits": [
            {
                **kit,
                "source_repository": "HACKLOVE340/hopefx-ai-execution-kits",
                "source_tree_sha256": "bf916e61c0288b22dbe743955c3f6a816d9e0935130aad255058c8d77257976e",
                "snapshot_sha256": "ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578",
                "status": "approved",
                "revoked": False,
                "runner_commit": TEST_RUNNER_COMMIT,
                "available": True,
                "unavailable_reason": None,
            }
            for kit in expected_runner_kits()
        ],
        "terminal": False,
        "arbitrary_arguments": False,
        "runtime": {"available": True},
    }


def client(role: str = "admin", sub: str = "op-admin") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)
    return TestClient(app)


def _request(job_type: RunnerJobType, **kwargs) -> RunnerJobRequest:
    return RunnerJobRequest(job_type=job_type, approval_ref="opaque-owner-ref-42", requested_by="op-admin", **kwargs)


def test_v2_payloads_are_fixed_complete_and_hmac_signed():
    secret = "unit-test-only-secret"
    runner = RunnerClient(base_url="http://runner.invalid", secret=secret)
    for job_type in KIT_JOB_TYPES:
        request = _request(job_type)
        signed = runner._signed(request)
        definition = KIT_DEFINITIONS[job_type]
        assert signed["manifest_version"] == 2
        assert signed["trust_root"] == trust_root()
        assert signed["trust_root"]["allowlist_sha256"] == ALLOWLIST_SHA256
        assert signed["trust_root"]["runner_commit"] == TEST_RUNNER_COMMIT
        assert signed["snapshot"]["sha256"] == "ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578"
        assert signed["execution_kit"]["kit_id"] == definition["kit_id"]
        assert signed["execution_kit"]["job_type"] == job_type
        assert signed["execution_kit"]["source_repository"] == "HACKLOVE340/hopefx-ai-execution-kits"
        assert signed["execution_kit"]["source_revision"] == "2412e62056a82a0048049c63861196cc15131621"
        assert (
            signed["execution_kit"]["source_tree_sha256"]
            == "bf916e61c0288b22dbe743955c3f6a816d9e0935130aad255058c8d77257976e"
        )
        assert signed["execution_kit"]["handler_sha256"] == definition["handler_sha256"]
        assert signed["execution_kit"]["contract_sha256"] == definition["contract_sha256"]
        assert signed["execution_kit"]["artifact_name"] == definition["artifact_name"]
        assert signed["snapshot"] == {
            "dataset_ref": "synthetic-demo-v1",
            "schema_version": 1,
            "classification": "synthetic",
            "source": "synthetic_fixture",
            "sha256": FIXTURE_SHA256,
        }
        assert signed["parameters"] == {
            "dataset_ref": "synthetic-demo-v1",
            "parameters": definition["parameters"],
        }
        scope = {
            field: signed[field]
            for field in (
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
        }
        assert signed["approval_scope_sha256"] == _canonical_sha256(scope)
        unsigned = dict(signed)
        signature = unsigned.pop("signature")
        expected = hmac.new(
            secret.encode(),
            json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode(),
            hashlib.sha256,
        ).hexdigest()
        assert hmac.compare_digest(signature, expected)


def test_kit_jobs_reject_caller_supplied_identity_and_input_options():
    for request in (
        {"job_type": "report", "approval_ref": "a", "requested_by": "op-admin", "profile": "smoke"},
        {
            "job_type": "backtest",
            "approval_ref": "a",
            "requested_by": "op-admin",
            "strategy_ref": "my-strategy",
        },
        {
            "job_type": "walk_forward",
            "approval_ref": "a",
            "requested_by": "op-admin",
            "dataset_ref": "approved_local_snapshot",
        },
        {"job_type": "monte_carlo", "approval_ref": "a", "requested_by": "op-admin", "years": "50"},
        {
            "job_type": "report",
            "approval_ref": "a",
            "requested_by": "op-admin",
            "kit_id": "caller-kit",
        },
        {
            "job_type": "report",
            "approval_ref": "a",
            "requested_by": "op-admin",
            "fixture_sha256": "bad",
        },
        {
            "job_type": "report",
            "approval_ref": "a",
            "requested_by": "op-admin",
            "url": "https://example.invalid",
        },
        {
            "job_type": "report",
            "approval_ref": "a",
            "requested_by": "op-admin",
            "snapshot": {"dataset_ref": "real-data"},
        },
    ):
        with pytest.raises(ValidationError):
            RunnerJobRequest.model_validate(request)


def test_job_to_kit_mapping_is_exact():
    expected = {
        "report": "report:v1.0.0",
        "backtest": "backtest:v1.0.0",
        "walk_forward": "walk_forward:v1.0.0",
        "monte_carlo": "monte_carlo:v1.0.0",
    }
    assert {job: KIT_DEFINITIONS[job]["kit_id"] for job in KIT_JOB_TYPES} == expected
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    wrong = {"trust_root": trust_root(), "execution_kits": expected_runner_kits()}
    wrong["execution_kits"][0]["kit_id"] = "backtest:v1.0.0"
    assert runner._catalog_matches(wrong) is False


def test_approval_scope_tampering_is_detectable_independently_of_hmac():
    payload = _request("report").payload()
    payload["approval_ref"] = "tampered-reference"
    changed_scope = {
        key: payload[key]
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
    }
    assert payload["approval_scope_sha256"] != _canonical_sha256(changed_scope)


def test_operator_binding_and_admin_role_guard(monkeypatch):
    class FakeClient:
        async def submit(self, body):
            return {"job_id": "job-1", "job_type": body.job_type, "status": "queued"}

    monkeypatch.setattr("api.ai_core_jobs.RunnerClient", FakeClient)
    body = {"job_type": "report", "approval_ref": "opaque", "requested_by": "op-admin"}
    # Caller identity is bound to the authenticated subject; role is checked
    # independently before accepting any runner submission.
    assert client().post("/api/ai-core/jobs", json={**body, "requested_by": "other-user"}).status_code == 403
    assert client(role="trader").post("/api/ai-core/jobs", json=body).status_code == 403
    response = client().post("/api/ai-core/jobs", json=body)
    assert response.status_code == 202
    assert response.json()["job_type"] == "report"


def test_unauthenticated_requests_cannot_use_runner_bridge():
    app = FastAPI()
    app.include_router(router)
    unauthenticated = TestClient(app)
    body = {"job_type": "report", "approval_ref": "opaque", "requested_by": "op-admin"}

    assert unauthenticated.get("/api/ai-core/jobs/catalog").status_code == 401
    assert unauthenticated.post("/api/ai-core/jobs", json=body).status_code == 401
    assert unauthenticated.get("/api/ai-core/jobs/job-1").status_code == 401
    assert unauthenticated.post("/api/ai-core/jobs/job-1/cancel").status_code == 401


def test_catalog_is_local_nonsecret_and_visible_when_unconfigured(monkeypatch):
    monkeypatch.delenv("AI_JOB_RUNNER_URL", raising=False)
    monkeypatch.delenv("AI_JOB_RUNNER_SECRET", raising=False)
    monkeypatch.delenv("AI_JOB_RUNNER_EXPECTED_COMMIT", raising=False)
    response = client().get("/api/ai-core/jobs/catalog")
    assert response.status_code == 200
    catalog = response.json()
    assert catalog["jobs"] == []
    assert catalog["runtime"]["configured"] is False
    assert catalog["runtime"]["available"] is False
    assert catalog["trust_root"] == trust_root()
    assert catalog["trust_root"]["runner_commit"] is None
    assert catalog["execution_kits"] == local_execution_kits()
    assert len(catalog["execution_kits"]) == 4
    assert all(kit["source_tree_sha256"] == SOURCE_TREE_SHA256 for kit in catalog["execution_kits"])
    assert all(kit["snapshot_sha256"] == FIXTURE_SHA256 for kit in catalog["execution_kits"])
    assert all("secret" not in key.lower() and "url" not in key.lower() for key in catalog)


def test_live_catalog_positive_and_mismatched_identity_is_unavailable():
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    assert runner._catalog_matches(_live_catalog())
    wrong_root = _live_catalog()
    wrong_root["trust_root"]["allowlist_sha256"] = "0" * 64
    assert runner._catalog_matches(wrong_root) is False
    wrong_kit = _live_catalog()
    wrong_kit["execution_kits"][-1]["handler_sha256"] = "0" * 64
    assert runner._catalog_matches(wrong_kit) is False


@pytest.mark.asyncio
async def test_catalog_runtime_status_and_submission_require_positive_live_match(monkeypatch):
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    monkeypatch.setattr(
        runner,
        "_live_catalog",
        lambda: _async_result(_live_catalog()),
    )
    positive = await runner.catalog()
    assert positive["runtime"] == {"configured": True, "available": True}

    mismatch = _live_catalog()
    mismatch["execution_kits"][0]["kit_id"] = "unapproved:v1"
    monkeypatch.setattr(runner, "_live_catalog", lambda: _async_result(mismatch))
    negative = await runner.catalog()
    assert negative["runtime"]["configured"] is True
    assert negative["runtime"]["available"] is False
    assert "does not match" in negative["runtime"]["reason"]
    with pytest.raises(RuntimeError, match="does not match"):
        await runner.submit(_request("report"))


async def _async_result(value):
    return value


def test_unconfigured_submit_returns_safe_503(monkeypatch):
    monkeypatch.delenv("AI_JOB_RUNNER_URL", raising=False)
    monkeypatch.delenv("AI_JOB_RUNNER_SECRET", raising=False)
    response = client().post(
        "/api/ai-core/jobs",
        json={"job_type": "report", "approval_ref": "opaque", "requested_by": "op-admin"},
    )
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


@pytest.mark.parametrize("job_type", ["test_suite", "docs_check"])
def test_legacy_jobs_remain_v1_without_kit_identity(job_type):
    payload = _request(job_type, profile="standard", dataset_ref="approved_local_snapshot", years="20").payload()
    assert "manifest_version" not in payload
    assert "trust_root" not in payload
    assert "execution_kit" not in payload
    assert "snapshot" not in payload
    assert "approval_scope_sha256" not in payload
    assert payload["parameters"] == {
        "profile": "standard",
        "dataset_ref": "approved_local_snapshot",
        "strategy_ref": None,
        "years": "20",
        "runs": "200",
    }


def test_job_policy_rows_exist():
    assert policy.capability_for("catalog") is not None
    assert policy.capability_for("submit") is not None
    assert policy.capability_for("get_job") is not None
    assert policy.capability_for("cancel") is not None


@pytest.mark.parametrize(
    "commit",
    [
        None,
        "",
        "main",
        "a" * 39,
        "a" * 41,
        "A" * 40,
        "g" * 40,
        " " + TEST_RUNNER_COMMIT,
        TEST_RUNNER_COMMIT + "\n",
    ],
)
def test_missing_or_malformed_commit_keeps_runtime_unconfigured(monkeypatch, commit):
    monkeypatch.setenv("AI_JOB_RUNNER_URL", "http://runner.invalid")
    monkeypatch.setenv("AI_JOB_RUNNER_SECRET", "server-only-secret")
    if commit is None:
        monkeypatch.delenv("AI_JOB_RUNNER_EXPECTED_COMMIT", raising=False)
    else:
        monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", commit)
    response = client().get("/api/ai-core/jobs/catalog")
    assert response.status_code == 200
    assert response.json()["runtime"]["configured"] is False
    assert response.json()["runtime"]["available"] is False
    assert response.json()["trust_root"]["runner_commit"] is None
    refused = client().post(
        "/api/ai-core/jobs",
        json={"job_type": "report", "approval_ref": "opaque", "requested_by": "op-admin"},
    )
    assert refused.status_code == 503
    assert "not configured" in refused.json()["detail"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("runner_commit", "f" * 40),
        ("runner_commit", None),
        ("allowlist_sha256", "f" * 64),
        ("version", True),
    ],
)
def test_live_catalog_rejects_wrong_or_malformed_trust_root(field, value):
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    live = _live_catalog()
    live["trust_root"][field] = value
    assert runner._catalog_matches(live) is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("terminal", True),
        ("terminal", 0),
        ("arbitrary_arguments", True),
        ("arbitrary_arguments", None),
        ("runtime", {"available": False, "reason": "revoked"}),
        ("runtime", {}),
    ],
)
@pytest.mark.asyncio
async def test_live_catalog_unsafe_policy_or_revocation_blocks_submit(monkeypatch, field, value):
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    live = _live_catalog()
    live[field] = value
    monkeypatch.setattr(runner, "_live_catalog", lambda: _async_result(live))
    assert (await runner.catalog())["runtime"]["available"] is False
    with pytest.raises(RuntimeError, match="does not match"):
        await runner.submit(_request("report"))


@pytest.mark.parametrize("job_type", KIT_JOB_TYPES)
@pytest.mark.parametrize(
    "field,value",
    [
        ("kit_id", "caller-kit"),
        ("execution_kit", {}),
        ("identity", {}),
        ("parameters", {"periods": 1}),
        ("snapshot", {"classification": "real"}),
        ("trust_root", {}),
        ("runner_commit", TEST_RUNNER_COMMIT),
        ("allowlist_sha256", "0" * 64),
        ("approval_scope_sha256", "0" * 64),
        ("resources", {}),
        ("signature", "0" * 64),
        ("unknown", True),
        ("profile", "smoke"),
        ("dataset_ref", "approved_local_snapshot"),
        ("strategy_ref", None),
        ("years", "8"),
        ("runs", "200"),
    ],
)
def test_unexpected_kit_api_inputs_return_422(job_type, field, value):
    response = client().post(
        "/api/ai-core/jobs",
        json={
            "job_type": job_type,
            "approval_ref": "opaque",
            "requested_by": "op-admin",
            field: value,
        },
    )
    assert response.status_code == 422


def test_unauthenticated_jobs_are_denied():
    app = FastAPI()
    app.include_router(router)
    anonymous = TestClient(app)
    assert anonymous.get("/api/ai-core/jobs/catalog").status_code == 401
    assert (
        anonymous.post(
            "/api/ai-core/jobs",
            json={"job_type": "report", "approval_ref": "opaque", "requested_by": "op-admin"},
        ).status_code
        == 401
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("status", "candidate"),
        ("revoked", True),
        ("revoked", 0),
        ("available", False),
        ("runner_commit", "f" * 40),
        ("source_tree_sha256", "0" * 64),
        ("source_tree_sha256", None),
        ("snapshot_sha256", "0" * 64),
        ("snapshot_sha256", None),
        ("parameters", {"periods": True}),
        ("unavailable_reason", "revoked"),
    ],
)
def test_catalog_rejects_unapproved_revoked_or_changed_entry(field, value):
    live = _live_catalog()
    live["execution_kits"][0][field] = value
    assert RunnerClient(base_url="http://runner.invalid", secret="test")._catalog_matches(live) is False


@pytest.mark.asyncio
async def test_http_catalog_and_submit_use_server_secret_and_exact_configured_pin(monkeypatch):
    original_client = httpx.AsyncClient
    live = _live_catalog()
    events = []

    def transport(request):
        assert request.headers["X-Runner-Secret"] == "server-only-secret"
        events.append((request.method, request.url.path))
        if request.url.path == "/v1/catalog":
            return httpx.Response(200, json=live)
        payload = json.loads(request.content)
        assert payload["trust_root"]["runner_commit"] == TEST_RUNNER_COMMIT
        assert payload["trust_root"]["allowlist_sha256"] == ALLOWLIST_SHA256
        assert payload["snapshot"]["sha256"] == "ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578"
        return httpx.Response(202, json={"job_id": payload["job_id"], "status": "queued"})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(transport), **kwargs),
    )
    runner = RunnerClient(
        base_url="http://runner.invalid",
        secret="server-only-secret",
        expected_commit=TEST_RUNNER_COMMIT,
    )
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", "f" * 40)
    assert (await runner.catalog())["runtime"]["available"] is True
    assert (await runner.submit(_request("report")))["status"] == "queued"
    assert events == [("GET", "/v1/catalog"), ("GET", "/v1/catalog"), ("POST", "/v1/jobs")]


@pytest.mark.parametrize("body,status", [(None, 200), ([], 200), ({}, 200), ({"error": "unauthorized"}, 401)])
@pytest.mark.asyncio
async def test_invalid_or_unauthenticated_live_catalog_blocks_http_submit(monkeypatch, body, status):
    original_client = httpx.AsyncClient

    def transport(request):
        assert request.method == "GET", "failed catalog verification must prevent POST"
        return httpx.Response(status, json=body)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(transport), **kwargs),
    )
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    assert (await runner.catalog())["runtime"]["available"] is False
    with pytest.raises(RuntimeError):
        await runner.submit(_request("report"))


@pytest.mark.parametrize("operation", ["submit", "get", "cancel"])
@pytest.mark.asyncio
async def test_malformed_runner_job_response_is_refused(monkeypatch, operation):
    original_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[]))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(transport=transport, **kwargs))
    runner = RunnerClient(base_url="http://runner.invalid", secret="test")
    monkeypatch.setattr(runner, "_live_catalog", lambda: _async_result(_live_catalog()))
    argument = _request("report") if operation == "submit" else "job-1"
    with pytest.raises(ValueError, match="not an object"):
        await getattr(runner, operation)(argument)
