"""The job-runner client's contract, checked over a mocked HTTP transport.

The client creates only fixed job manifests, signs them, and sends them with the
shared secret in a header. These tests pin the URL, the header, the signature,
the fixed paper/no-network fields, and the refusal to run unconfigured. They do
not contact any runner.
"""

from __future__ import annotations

from typing import Any

import hashlib
import hmac
import json

import httpx
import pytest
from pydantic import ValidationError

from ai import job_runner_client as jrc
from ai.job_runner_client import (
    RunnerClient,
    RunnerJobRequest,
    expected_runner_kits,
    trust_root,
)

BASE = "https://runner.test"
SECRET = "s3cret-for-tests"  # pragma: allowlist secret
EXPECTED_COMMIT = "a" * 40


def _request(**overrides: Any) -> RunnerJobRequest:
    data: dict[str, Any] = {"job_type": "report", "approval_ref": "APR-1", "requested_by": "op-1"}
    data.update(overrides)
    return RunnerJobRequest(**data)


@pytest.fixture
def seen(monkeypatch):
    """Route every client call through a MockTransport and record what was sent."""
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", EXPECTED_COMMIT)
    calls: list[httpx.Request] = []
    responder = {"status": 200, "body": {"ok": True}}
    live_catalog = {
        "trust_root": trust_root(EXPECTED_COMMIT),
        "execution_kits": expected_runner_kits(EXPECTED_COMMIT),
        "runtime": {"available": True},
        "terminal": False,
        "arbitrary_arguments": False,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        body = live_catalog if request.url.path == "/v1/catalog" else responder["body"]
        return httpx.Response(responder["status"], json=body)

    real = httpx.AsyncClient

    def factory(**kwargs):
        return real(transport=httpx.MockTransport(handler), timeout=kwargs.get("timeout"))

    monkeypatch.setattr(jrc.httpx, "AsyncClient", factory)
    return {"calls": calls, "responder": responder}


class TestRefusesUnconfigured:
    @pytest.mark.asyncio
    async def test_no_base_url_refuses_every_call(self, seen):
        client = RunnerClient(base_url="", secret=SECRET)
        catalog = await client.catalog()
        assert catalog["runtime"]["configured"] is False
        assert catalog["runtime"]["available"] is False
        with pytest.raises(RuntimeError, match="not configured"):
            await client.get("job-1")
        assert seen["calls"] == []  # nothing was sent

    @pytest.mark.asyncio
    async def test_no_secret_refuses_every_call(self, seen, monkeypatch):
        monkeypatch.delenv("AI_JOB_RUNNER_SECRET", raising=False)
        client = RunnerClient(base_url=BASE, secret="")
        with pytest.raises(RuntimeError, match="not configured"):
            await client.submit(_request())
        with pytest.raises(RuntimeError, match="not configured"):
            await client.cancel("job-1")
        assert seen["calls"] == []

    def test_secret_comes_from_the_environment_when_not_passed(self, monkeypatch):
        monkeypatch.setenv("AI_JOB_RUNNER_SECRET", "from-env")
        assert RunnerClient(base_url=BASE).secret == "from-env"  # pragma: allowlist secret

    def test_base_url_trailing_slash_is_removed(self):
        assert RunnerClient(base_url=BASE + "/", secret=SECRET).base_url == BASE


class TestEndpointsAndHeader:
    @pytest.mark.asyncio
    async def test_catalog_gets_the_catalog_with_the_secret_header(self, seen):
        client = RunnerClient(base_url=BASE, secret=SECRET)
        catalog = await client.catalog()
        assert catalog["runtime"]["available"] is True
        (request,) = seen["calls"]
        assert request.method == "GET"
        assert str(request.url) == f"{BASE}/v1/catalog"
        assert request.headers["X-Runner-Secret"] == SECRET

    @pytest.mark.asyncio
    async def test_get_and_cancel_address_the_job(self, seen):
        client = RunnerClient(base_url=BASE, secret=SECRET)
        await client.get("job-42")
        await client.cancel("job-42")
        get_call, cancel_call = seen["calls"]
        assert get_call.method == "GET" and str(get_call.url) == f"{BASE}/v1/jobs/job-42"
        assert cancel_call.method == "POST" and str(cancel_call.url) == f"{BASE}/v1/jobs/job-42/cancel"
        assert cancel_call.headers["X-Runner-Secret"] == SECRET

    @pytest.mark.asyncio
    async def test_a_server_error_marks_the_catalog_unavailable(self, seen):
        seen["responder"]["status"] = 503
        client = RunnerClient(base_url=BASE, secret=SECRET)
        catalog = await client.catalog()
        assert catalog["runtime"]["configured"] is True
        assert catalog["runtime"]["available"] is False
        assert "HTTPStatusError" in catalog["runtime"]["reason"]


class TestSubmittedManifest:
    @pytest.mark.asyncio
    async def test_submit_posts_a_signed_paper_manifest(self, seen):
        client = RunnerClient(base_url=BASE, secret=SECRET)
        await client.submit(_request())
        request = next(call for call in seen["calls"] if call.method == "POST")
        assert str(request.url) == f"{BASE}/v1/jobs"
        body = json.loads(request.content)
        assert body["environment"] == "paper"
        assert body["network"] == "disabled"
        assert body["job_type"] == "report"
        assert body["expires_at"] - body["created_at"] == 300

    @pytest.mark.asyncio
    async def test_signature_verifies_over_the_canonical_payload(self, seen):
        client = RunnerClient(base_url=BASE, secret=SECRET)
        await client.submit(_request())
        request = next(call for call in seen["calls"] if call.method == "POST")
        body = json.loads(request.content)
        signature = body.pop("signature")
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        expected = hmac.new(SECRET.encode(), canonical, hashlib.sha256).hexdigest()
        assert hmac.compare_digest(signature, expected)

    def test_altering_the_payload_breaks_the_signature(self):
        client = RunnerClient(base_url=BASE, secret=SECRET, expected_commit=EXPECTED_COMMIT)
        signed = client._signed(_request())
        signature = signed.pop("signature")
        signed["parameters"]["runs"] = "1000"  # a tampered field
        canonical = json.dumps(signed, sort_keys=True, separators=(",", ":")).encode()
        assert not hmac.compare_digest(signature, hmac.new(SECRET.encode(), canonical, hashlib.sha256).hexdigest())

    def test_each_manifest_has_a_fresh_job_id_and_nonce(self):
        first = _request().payload()
        second = _request().payload()
        assert first["job_id"] != second["job_id"]
        assert first["nonce"] != second["nonce"]


class TestRequestValidation:
    def test_an_unknown_job_type_is_refused(self):
        with pytest.raises(ValidationError):
            _request(job_type="deploy_model")

    def test_an_empty_approval_reference_is_refused(self):
        with pytest.raises(ValidationError):
            _request(approval_ref="")

    def test_the_dataset_is_fixed_to_the_approved_snapshot(self):
        with pytest.raises(ValidationError):
            _request(dataset_ref="live_feed")

    def test_default_resources_are_bounded(self):
        resources = _request().payload()["resources"]
        assert resources["timeout_seconds"] == 900
        assert resources["max_output_bytes"] == 1_000_000
        assert resources["max_artifact_bytes"] == 16_000_000
