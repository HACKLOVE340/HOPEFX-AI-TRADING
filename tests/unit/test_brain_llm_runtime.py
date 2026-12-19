"""Regression tests for the api/brain.py raw-LLM endpoints.

Locks in three fixes:

1. **API-key leak.** ``_detect_llm_backend()`` returns (backend, api_key), but
   /brain/health, /brain/complete and /brain/embed unpacked it as
   (backend, model) — so /brain/health returned the raw ANTHROPIC/OPENAI API
   key to the browser as the "model" field, and /brain/complete passed the key
   as the OpenAI model name (failing every call with a 502).

2. **Anthropic support.** The platform's primary backend is Anthropic
   (generate-strategy and chat both use it via LLMAgent), yet the raw
   endpoints only had openai/ollama branches — with ANTHROPIC_API_KEY set
   they returned 503 "No LLM backend configured".

3. **Honest fallbacks.** Anthropic has no embeddings API; /brain/embed now
   falls through to OpenAI/Ollama or 503s with an accurate message.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

SECRET_KEY = "sk-ant-VERY-SECRET-KEY-do-not-leak"  # pragma: allowlist secret


@pytest.fixture()
def client() -> TestClient:
    from api.brain import router as brain_router

    app = FastAPI()
    _user = TokenPayload(sub="test-user", role="trader")
    app.dependency_overrides[get_current_user] = lambda: _user
    app.include_router(brain_router)
    return TestClient(app, raise_server_exceptions=False)


class TestRuntimeDetection:
    def test_anthropic_key_maps_to_model_name_not_key(self, monkeypatch):
        from api.brain import _detect_llm_runtime

        monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET_KEY)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("LLM_BACKEND", raising=False)
        backend, model = _detect_llm_runtime()
        assert backend == "anthropic"
        assert model and SECRET_KEY not in model

    def test_openai_key_maps_to_model_name_not_key(self, monkeypatch):
        from api.brain import _detect_llm_runtime

        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.setenv("OPENAI_API_KEY", SECRET_KEY)
        monkeypatch.delenv("LLM_BACKEND", raising=False)
        backend, model = _detect_llm_runtime()
        assert backend == "openai"
        assert model and SECRET_KEY not in model

    def test_ollama_fallback_when_no_cloud_keys(self, monkeypatch):
        from api.brain import _detect_llm_runtime

        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("LLM_BACKEND", raising=False)
        monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
        backend, model = _detect_llm_runtime()
        assert backend == "ollama"
        assert model

    def test_no_backend_when_nothing_configured(self, monkeypatch):
        from api.brain import _detect_llm_runtime

        for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OLLAMA_BASE_URL", "LLM_BACKEND"):
            monkeypatch.delenv(var, raising=False)
        assert _detect_llm_runtime() == (None, None)


class TestHealthNeverLeaksKey:
    def test_health_response_does_not_contain_api_key(self, client, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET_KEY)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("LLM_BACKEND", raising=False)
        # Whatever the probe outcome (network may be unavailable), the key
        # must never appear anywhere in the response.
        resp = client.get("/api/brain/health")
        assert resp.status_code == 200
        assert SECRET_KEY not in resp.text
        data = resp.json()
        assert data["backend"] == "anthropic"
        assert data["model"] and SECRET_KEY not in str(data["model"])

    def test_health_no_backend_gives_actionable_detail(self, client, monkeypatch):
        for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OLLAMA_BASE_URL", "LLM_BACKEND"):
            monkeypatch.delenv(var, raising=False)
        resp = client.get("/api/brain/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["available"] is False
        assert "ANTHROPIC_API_KEY" in (data["detail"] or "")


class TestCompleteAnthropicBranch:
    def test_completion_exposes_cache_age_and_fallback_reason(self, client, monkeypatch):
        from ai.gateway import adapters, client as gateway

        monkeypatch.setattr(adapters, "build_providers", lambda: {"openai": object()})
        monkeypatch.setattr(
            gateway.GatewayClient,
            "call_sync",
            lambda *args, **kwargs: gateway.ModelResponse(
                text="fallback answer",
                provider="openai",
                model="gpt-5.5",
                latency_ms=0.0,
                cached=True,
                cache_age_s=12.5,
                downgraded_from="claude-opus-5",
                downgrade_reason="timeout",
            ),
        )
        data = client.post("/api/brain/complete", json={"prompt": "hi"}).json()
        assert data["cached"] is True and data["cache_age_s"] == 12.5
        assert data["downgraded_from"] == "claude-opus-5" and data["downgrade_reason"] == "timeout"

    def test_complete_goes_through_the_gateway_and_never_echoes_the_key(self, client, monkeypatch):
        """The endpoint no longer builds the vendor request itself.

        It used to post to api.anthropic.com inline, which put the platform's
        only model endpoint outside the spend ceiling, the fall-through chain,
        the guardrails and the audit record. The key-leak assertion this test
        was written for still holds, one layer down: the credential goes in the
        header, never in the body, and never in the response.
        """
        import ai.gateway.adapters as adapters_mod
        from api.superadmin import platform

        # Credentials alone do not authorize hosted inference: opt in via the
        # durable platform policy read by the gateway on every request.
        monkeypatch.setattr(
            platform,
            "_get_config_store",
            lambda: SimpleNamespace(read_with_status=lambda key: ('{"llm_local_only": false}', True)),
        )

        monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET_KEY)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)

        class _FakeResp:
            status_code = 200

            @staticmethod
            def json():
                return {
                    "content": [{"type": "text", "text": "hello from claude"}],
                    "usage": {"input_tokens": 3, "output_tokens": 5},
                }

        # Replace the provider's leased transport, not httpx.Client.post: the
        # latter also intercepts the TestClient request to the local API.
        from contextlib import nullcontext

        calls = []

        def _fake_post(url, *, headers, timeout, content=None, json=None):
            import json as json_module

            calls.append(url)
            body = json if json is not None else json_module.loads(content)
            assert body["model"] and SECRET_KEY not in body["model"]
            assert headers["x-api-key"] == SECRET_KEY
            assert SECRET_KEY not in str(body), "the key reached the request body"
            return _FakeResp()

        monkeypatch.setattr(
            adapters_mod, "_borrow_http_client", lambda **_kwargs: nullcontext(SimpleNamespace(post=_fake_post))
        )

        resp = client.post("/api/brain/complete", json={"prompt": "hi"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["text"] == "hello from claude"
        assert data["backend"] == "anthropic"
        assert len(calls) == 1
        assert SECRET_KEY not in resp.text

    def test_complete_503_mentions_all_backends(self, client, monkeypatch):
        import ai.gateway.adapters as adapters_mod

        # The route asks the provider factory, not the display/runtime detector.
        # Keep the test independent from credentials configured in the test host.
        monkeypatch.setattr(adapters_mod, "build_providers", lambda: {})
        resp = client.post("/api/brain/complete", json={"prompt": "hi"})
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        for backend in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "OLLAMA_BASE_URL"):
            assert backend in detail


class TestEmbedAnthropicFallback:
    def test_embed_anthropic_without_embedding_backend_503s_accurately(self, client, monkeypatch):
        """ "Anthropic is configured but cannot embed" is not "nothing is configured"."""
        import api.brain as brain_mod

        monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET_KEY)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        with patch.object(brain_mod, "_detect_llm_runtime", return_value=("anthropic", "claude-sonnet-4-6")):
            resp = client.post("/api/brain/embed", json={"input": "text"})
        assert resp.status_code == 503
        assert "no embeddings API" in resp.json()["detail"]
        assert "OPENAI_API_KEY" in resp.json()["detail"], "the 503 must name the fix, not just the problem"
