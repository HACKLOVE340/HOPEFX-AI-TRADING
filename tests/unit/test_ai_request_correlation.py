"""HTTP request IDs join model audit records without accepting unsafe headers."""

import asyncio
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.gateway import audit
from core.middleware import setup_security_headers


def test_http_request_id_reaches_audit_across_worker_thread():
    app = FastAPI()
    setup_security_headers(app)

    @app.get("/api/probe")
    async def probe():
        return await asyncio.to_thread(_audit_id)

    with TestClient(app) as client:
        response = client.get("/api/probe", headers={"X-Request-ID": "trace-123"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-123"
    assert response.json() == {"correlation_id": "trace-123"}


def test_untrusted_request_id_is_replaced_before_audit_and_response():
    app = FastAPI()
    setup_security_headers(app)

    @app.get("/api/probe")
    async def probe():
        return await asyncio.to_thread(_audit_id)

    with TestClient(app) as client:
        response = client.get("/api/probe", headers={"X-Request-ID": "untrusted value"})
    identifier = response.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f-]{36}", identifier)
    assert response.json() == {"correlation_id": identifier}


def test_out_of_band_calls_get_distinct_correlation_ids():
    first = _audit_id()["correlation_id"]
    second = _audit_id()["correlation_id"]
    assert first != second
    assert re.fullmatch(r"[0-9a-f-]{36}", first)


def _audit_id():
    return {
        "correlation_id": audit.record_call(
            operator="test",
            role="reasoning",
            prompt="test",
            attempts=[],
            served_by=None,
            model=None,
            latency_ms=0,
            cost_usd=0,
            tokens_in=0,
            tokens_out=0,
        )["correlation_id"]
    }
