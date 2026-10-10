# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The local (Ollama) leg the chain names must be a leg the gateway can call.

Measured on 2026-10-01, with an Ollama server answering on its default address
and no ``OLLAMA_BASE_URL`` set:

* ``resolve_chain("reasoning")`` led with ``ollama`` — the readiness PROBE said
  the server was up, so the chain promoted it, correctly;
* ``build_providers()`` returned ``{}`` — it asks only whether the env var is a
  non-empty string, so the adapter the chain had just promoted was absent;
* ``GatewayClient.call_sync`` therefore skipped the local leg as
  ``no_credentials`` and raised ``NoProviderAvailable``.

Two halves of the gateway disagreed about whether the local runtime exists. The
chain's own docstring is right that "a string is not a server" — and the
converse holds too: a server without a string is still a server.

The same file pins the three other places the local leg could not do its job:

* a model that is not pulled answers HTTP 404, which mapped to ``bad_request``
  and HALTED the chain instead of falling through to the next leg;
* the adapter could not carry an image at all, so a deployment whose only
  vision-capable model is local (llava, llama3.2-vision, ...) had no vision;
* the vision role's local leg was the TEXT model, so even an image-capable
  adapter would have handed a picture to a model that cannot see it;
* ``stream_sync`` degraded a non-streaming leg to ``complete()`` and dropped
  the images on the way, asking a vision model about a picture it never got.
"""

from __future__ import annotations

import base64
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.unit

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"pixels").decode()


def _route_ollama_posts(monkeypatch, handler):
    """Ollama is reached through `httpx.Client(trust_env=False)` — no inherited
    proxy may see a local prompt — so the wire is intercepted there."""
    from contextlib import nullcontext
    from types import SimpleNamespace

    from ai.gateway import adapters

    monkeypatch.setattr(adapters.httpx, "Client", lambda **kw: nullcontext(SimpleNamespace(post=handler)))


# ── build_providers agrees with the chain about the local runtime ────────────


def test_a_ready_local_runtime_is_a_provider_even_without_the_env_var(monkeypatch):
    from ai.gateway import adapters

    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    with patch("ai.gateway.chain._local_is_ready", return_value=True):
        providers = adapters.build_providers()

    assert "ollama" in providers, (
        f"the chain promotes a ready local runtime; the provider map must contain it, got {sorted(providers)}"
    )


def test_an_absent_local_runtime_is_still_absent(monkeypatch):
    from ai.gateway import adapters

    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    with patch("ai.gateway.chain._local_is_ready", return_value=False):
        providers = adapters.build_providers()

    assert "ollama" not in providers


def test_a_keyless_deployment_with_local_up_is_answered_end_to_end(monkeypatch):
    """The whole path: no keys, a local server, one request — it is answered."""
    from ai.gateway import adapters
    from ai.gateway.client import GatewayClient, ModelRequest

    for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "OLLAMA_BASE_URL"):
        monkeypatch.delenv(var, raising=False)

    class _Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"response": "local answer"}

    calls = []

    def _post(url, **kw):
        calls.append((url, kw["json"]))
        return _Resp()

    _route_ollama_posts(monkeypatch, _post)
    with (
        patch("ai.gateway.chain._local_is_ready", return_value=True),
        patch("ai.gateway.chain._stored_config", return_value={"llm_local_only": False}),
    ):
        client = GatewayClient(adapters.build_providers(), cache=None)
        response = client.call_sync(ModelRequest(role="reasoning", prompt="hello"), operator="t")

    assert response.provider == "ollama"
    assert response.text == "local answer"
    assert calls and calls[0][0].endswith("/api/generate")


# ── a model that is not pulled is a leg that cannot serve ────────────────────


def test_an_unpulled_local_model_falls_through_rather_than_halting(monkeypatch):
    from ai.gateway import adapters
    from ai.gateway.chain import should_fall_through
    from ai.gateway.client import ProviderError

    class _Resp:
        status_code = 404
        text = '{"error":"model \\"llama3\\" not found, try pulling it first"}'

        @staticmethod
        def json():
            return {"error": 'model "llama3" not found'}

    _route_ollama_posts(monkeypatch, lambda *a, **k: _Resp())

    with pytest.raises(ProviderError) as caught:
        adapters.OllamaAdapter().complete(model="llama3", prompt="hi", timeout_s=1.0)

    assert should_fall_through(caught.value.reason), (
        f"an unpulled model reported {caught.value.reason!r}, which halts the chain"
    )


# ── the local adapter can carry an image, but only to a model that can see ───


def test_ollama_knows_which_models_can_see(monkeypatch):
    from ai.gateway.adapters import OllamaAdapter

    monkeypatch.delenv("OLLAMA_VISION_MODELS", raising=False)
    adapter = OllamaAdapter()
    adapter._capability_cache.clear()
    with patch.object(OllamaAdapter, "_show_capabilities", return_value=None):
        assert adapter.accepts_images("llava")
        assert adapter.accepts_images("llava:13b")
        assert adapter.accepts_images("llama3.2-vision:11b")
        assert not adapter.accepts_images("llama3")
        assert not adapter.accepts_images("qwen2.5:7b")


def test_an_operator_can_declare_a_vision_model(monkeypatch):
    from ai.gateway.adapters import OllamaAdapter

    monkeypatch.setenv("OLLAMA_VISION_MODELS", "my-house-vlm, other")
    adapter = OllamaAdapter()
    adapter._capability_cache.clear()
    with patch.object(OllamaAdapter, "_show_capabilities", return_value=None):
        assert adapter.accepts_images("my-house-vlm:latest")


def test_the_server_reported_capability_wins(monkeypatch):
    """Newer Ollama reports `capabilities` from /api/show — a measurement beats a name list."""
    from ai.gateway.adapters import OllamaAdapter

    monkeypatch.delenv("OLLAMA_VISION_MODELS", raising=False)
    adapter = OllamaAdapter()
    adapter._capability_cache.clear()
    with patch.object(OllamaAdapter, "_show_capabilities", return_value=("completion", "vision")):
        assert adapter.accepts_images("some-new-family:3b")
    adapter._capability_cache.clear()
    with patch.object(OllamaAdapter, "_show_capabilities", return_value=("completion",)):
        assert not adapter.accepts_images("llava")


def test_ollama_sends_the_image_on_the_wire(monkeypatch):
    from ai.gateway import adapters
    from ai.gateway.client import ImageRef

    sent = {}

    class _Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"response": "a chart"}

    def _post(url, **kw):
        sent.update(kw["json"])
        return _Resp()

    _route_ollama_posts(monkeypatch, _post)
    adapters.OllamaAdapter().complete(
        model="llava", prompt="what is this", timeout_s=1.0, images=(ImageRef("image/png", PNG),)
    )

    assert sent.get("images") == [PNG], "Ollama takes raw base64 in `images`; it was not sent"


def test_the_gateway_skips_a_local_text_model_for_an_image(monkeypatch):
    """A blind leg is skipped, never handed a picture — per MODEL, not per vendor."""
    from ai.gateway.chain import ChainLeg
    from ai.gateway.client import GatewayClient, ImageRef, ModelRequest, NoProviderAvailable

    class _Local:
        supports_images = True

        def __init__(self):
            self.calls = []

        def accepts_images(self, model):
            return model == "llava"

        def complete(self, *, model, prompt, timeout_s, images=()):
            self.calls.append(model)

            class R:
                text, cost_usd, tokens_in, tokens_out = "seen", 0.0, 1, 1

            return R()

    local = _Local()
    client = GatewayClient({"ollama": local}, cache=None)
    request = ModelRequest(role="vision", prompt="look", images=(ImageRef("image/png", PNG),))

    with patch("ai.gateway.client.resolve_chain", return_value=(ChainLeg("ollama", "llama3"),)):
        with pytest.raises(NoProviderAvailable):
            client.call_sync(request, operator="t")
    assert local.calls == [], "a text-only local model was handed an image"

    with patch("ai.gateway.client.resolve_chain", return_value=(ChainLeg("ollama", "llava"),)):
        assert client.call_sync(request, operator="t").text == "seen"
    assert local.calls == ["llava"]


# ── the vision role's local leg is a vision model ────────────────────────────


def test_the_vision_chain_local_leg_is_a_vision_model(monkeypatch):
    from ai.gateway import chain

    monkeypatch.delenv("OLLAMA_VISION_MODEL", raising=False)
    with (
        patch("ai.gateway.chain._stored_config", return_value={"llm_local_only": True}),
        patch("ai.gateway.chain._local_is_ready", return_value=True),
    ):
        vision = chain.resolve_chain("vision")
        text = chain.resolve_chain("reasoning")

    assert vision[0].provider == chain.LOCAL_PROVIDER
    assert vision[0].model == chain.DEFAULT_LOCAL_VISION_MODEL
    assert text[0].model != chain.DEFAULT_LOCAL_VISION_MODEL


def test_the_local_vision_model_is_configurable(monkeypatch):
    from ai.gateway import chain

    with (
        patch(
            "ai.gateway.chain._stored_config",
            return_value={"llm_local_only": True, "llm_local_vision_model": "llama3.2-vision"},
        ),
        patch("ai.gateway.chain._local_is_ready", return_value=True),
    ):
        assert chain.resolve_chain("vision")[0].model == "llama3.2-vision"


def test_the_local_text_model_follows_the_models_the_box_was_told_to_pull(monkeypatch):
    """`LOCAL_MODEL_NAMES` is what the runtime pulls; naming any other model asks for a 404."""
    from ai.gateway import chain

    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.setenv("LOCAL_MODEL_NAMES", "qwen2.5:3b,llava")
    with (
        patch("ai.gateway.chain._stored_config", return_value={"llm_local_only": True}),
        patch("ai.gateway.chain._local_is_ready", return_value=True),
    ):
        assert chain.resolve_chain("reasoning")[0].model == "qwen2.5:3b"

    # The platform config merges in its default ("llama3"), which cannot be
    # told apart from a saved "llama3" — so the default yields to what the box
    # was told to pull...
    with (
        patch("ai.gateway.chain._stored_config", return_value={"llm_local_only": True, "llm_local_model": "llama3"}),
        patch("ai.gateway.chain._local_is_ready", return_value=True),
    ):
        assert chain.resolve_chain("reasoning")[0].model == "qwen2.5:3b"

    # ...and any other saved model is a deliberate superadmin choice, which wins.
    with (
        patch("ai.gateway.chain._stored_config", return_value={"llm_local_only": True, "llm_local_model": "mistral"}),
        patch("ai.gateway.chain._local_is_ready", return_value=True),
    ):
        assert chain.resolve_chain("reasoning")[0].model == "mistral"


# ── a degraded stream keeps its images ────────────────────────────────────────


def test_a_non_streaming_vision_leg_still_receives_the_image():
    from ai.gateway.chain import ChainLeg
    from ai.gateway.client import GatewayClient, ImageRef, ModelRequest

    class _Buffered:
        supports_images = True
        supports_streaming = False

        def __init__(self):
            self.images = None

        def complete(self, *, model, prompt, timeout_s, images=()):
            self.images = images

            class R:
                text, cost_usd, tokens_in, tokens_out = "a chart", 0.0, 1, 1

            return R()

    leg = _Buffered()
    client = GatewayClient({"google": leg}, cache=None)
    image = ImageRef("image/png", PNG)
    with patch("ai.gateway.client.resolve_chain", return_value=(ChainLeg("google", "gemini"),)):
        text = "".join(client.stream_sync(ModelRequest(role="vision", prompt="look", images=(image,)), operator="t"))

    assert text == "a chart"
    assert leg.images == (image,), "the degraded stream path dropped the image"
