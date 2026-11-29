"""Cloud voice obeys the presence audience and the hosted-egress policy (owner, 2026-11-29).

* Presence voice (``surface="presence"``) requires ``PRESENCE_ROLE`` (superadmin),
  the same constant that decides who may see the presence at all.
* A hosted STT/TTS call is made only when ``ai.gateway.chain.egress_policy_state()``
  says hosted vendors are allowed (§A22). Otherwise the route answers 503 BEFORE
  any provider request, and the browser falls back to Web Speech.
"""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "unit-test-voice-secret-key-32chars!!!!")

from api.auth import TokenPayload, get_current_user
from api.voice import router as voice_router

pytestmark = pytest.mark.unit


class _Resp:
    status_code = 200
    content = b"ID3audio"

    def json(self):
        return {"text": "hello"}


def _client(role: str) -> TestClient:
    app = FastAPI()
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="u", role=role)
    app.include_router(voice_router)
    return TestClient(app)


@pytest.fixture()
def keys(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")


def _egress(allowed: bool):
    state = {"state": "hosted_allowed" if allowed else "local_only_unsaved", "hosted_allowed": allowed, "detail": "x"}
    return patch("ai.gateway.chain.egress_policy_state", return_value=state)


def test_hosted_tts_is_refused_before_any_provider_call_when_egress_is_not_allowed(keys):
    post = AsyncMock(return_value=_Resp())
    with _egress(False), patch("httpx.AsyncClient.post", post):
        r = _client("superadmin").post("/api/voice/tts", json={"text": "hi"})
    assert r.status_code == 503
    assert "egress" in r.json()["detail"].lower()
    post.assert_not_called()


def test_hosted_stt_is_refused_before_any_provider_call_when_egress_is_not_allowed(keys):
    post = AsyncMock(return_value=_Resp())
    with _egress(False), patch("httpx.AsyncClient.post", post):
        r = _client("superadmin").post("/api/voice/stt", files={"audio": ("a.webm", b"x", "audio/webm")})
    assert r.status_code == 503
    post.assert_not_called()


def test_egress_policy_that_cannot_be_read_refuses(keys):
    post = AsyncMock(return_value=_Resp())
    with (
        patch("ai.gateway.chain.egress_policy_state", side_effect=RuntimeError("db down")),
        patch("httpx.AsyncClient.post", post),
    ):
        r = _client("superadmin").post("/api/voice/tts", json={"text": "hi"})
    assert r.status_code == 503
    post.assert_not_called()


def test_hosted_tts_runs_when_egress_is_allowed(keys):
    with _egress(True), patch("httpx.AsyncClient.post", AsyncMock(return_value=_Resp())):
        r = _client("trader").post("/api/voice/tts", json={"text": "hi"})
    assert r.status_code == 200


@pytest.mark.parametrize("role", ["trader", "admin"])
def test_presence_voice_needs_the_presence_role(keys, role):
    post = AsyncMock(return_value=_Resp())
    with _egress(True), patch("httpx.AsyncClient.post", post):
        r = _client(role).post("/api/voice/tts", json={"text": "hi", "surface": "presence"})
        s = _client(role).post(
            "/api/voice/stt", files={"audio": ("a.webm", b"x", "audio/webm")}, data={"surface": "presence"}
        )
    assert r.status_code == 403
    assert s.status_code == 403
    post.assert_not_called()


def test_presence_voice_is_served_to_the_presence_role(keys):
    from api.ai_presence_signals import PRESENCE_ROLE

    with _egress(True), patch("httpx.AsyncClient.post", AsyncMock(return_value=_Resp())):
        r = _client(PRESENCE_ROLE).post("/api/voice/tts", json={"text": "hi", "surface": "presence"})
    assert r.status_code == 200


def test_status_reports_the_egress_block(keys):
    with _egress(False):
        body = _client("trader").get("/api/voice/status").json()
    assert body["tts_available"] is False
    assert body["stt_available"] is False
    assert body["hosted_egress_allowed"] is False
