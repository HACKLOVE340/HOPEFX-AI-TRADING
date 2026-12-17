"""Task 7's last mile — real vendor adapters, and one door for every model call.

The gateway existed but nothing reached a vendor through it: routing, budget,
fall-through and audit were all in place around a `Provider` protocol that only
tests implemented. Meanwhile `api/brain.py` and `brain/llm_agent.py` still
called Anthropic, OpenAI and Ollama inline -- so the controls were real and
bypassed, which is this audit's signature defect wearing the fix's clothes.

Two things decide whether an adapter is honest:

* **The reason code it raises.** `chain.should_fall_through` obeys it exactly,
  so mapping a malformed request to "timeout" would retry a request every leg
  will reject identically, and mapping an outage to "bad_request" would strand
  a working second vendor. The mapping is asserted, not assumed.
* **What it never returns.** The key that authenticates the call must not reach
  the response, the exception message, or a log line.
"""

from __future__ import annotations

from typing import Any, cast

import httpx
import pytest

from ai.gateway import adapters
from ai.gateway.client import ProviderError


class _Response:
    """Minimal stand-in for httpx.Response."""

    def __init__(self, status_code: int, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.text = str(payload)

    def json(self) -> dict:
        return self._payload


def test_provider_transport_pool_reuses_bounded_clients_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    adapters._reset_http_clients_for_testing()
    created = []

    class _Client:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.close_count = 0
            self.post_count = 0
            self.get_count = 0
            created.append(self)

        @property
        def is_closed(self) -> bool:
            return self.close_count > 0

        def post(self, url: str, **_kwargs):
            self.post_count += 1
            if "/api/generate" in url:
                return _Response(200, {"response": "local answer"})
            return _Response(200, {"content": [{"type": "text", "text": "hosted answer"}], "usage": {}})

        def get(self, _url: str, **_kwargs):
            self.get_count += 1
            return _Response(200)

        def close(self) -> None:
            self.close_count += 1

    monkeypatch.setattr(adapters.httpx, "Client", _Client)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")  # pragma: allowlist secret
    local_result_1 = adapters.OllamaAdapter().complete(model="llama3", prompt="one", timeout_s=1.0)
    local_result_2 = adapters.OllamaAdapter().complete(model="llama3", prompt="two", timeout_s=1.0)
    hosted_adapter = adapters.AnthropicAdapter()
    hosted_result_1 = hosted_adapter.complete(model="claude-opus-5", prompt="three", timeout_s=1.0)
    hosted_result_2 = hosted_adapter.complete(model="claude-opus-5", prompt="four", timeout_s=1.0)

    class _ProbeAdapter(adapters._HttpAdapter):
        provider = "probe"
        probe_url = "https://provider.invalid/health"

    assert _ProbeAdapter().probe(timeout_s=1.0) == (True, "")
    local_first, cloud = created

    assert local_result_1.text == local_result_2.text == "local answer"
    assert hosted_result_1.text == hosted_result_2.text == "hosted answer"
    assert local_first.post_count == 2
    assert cloud.post_count == 2
    assert cloud.get_count == 1
    assert cloud is not local_first
    assert len(created) == 2
    assert local_first.kwargs["trust_env"] is False
    assert cloud.kwargs["trust_env"] is True
    for client in created:
        limits = client.kwargs["limits"]
        assert limits.max_connections == 32
        assert limits.max_keepalive_connections == 16
        assert limits.keepalive_expiry == 30.0

    adapters.close_http_clients()
    assert [client.close_count for client in created] == [1, 1]
    with pytest.raises(RuntimeError, match="shutting down"):
        with adapters._borrow_http_client(trust_environment=False):
            pass
    adapters.start_http_clients()
    with adapters._borrow_http_client(trust_environment=False) as replacement:
        assert replacement is not local_first
    adapters.close_http_clients()
    assert [client.close_count for client in created] == [1, 1, 1]
    adapters._reset_http_clients_for_testing()


def _install_fake_transport(monkeypatch: pytest.MonkeyPatch, post) -> None:
    from contextlib import nullcontext

    class _Client:
        def post(self, *args, **kwargs):
            return post(*args, **kwargs)

    client = _Client()
    monkeypatch.setattr(adapters, "_borrow_http_client", lambda **_kwargs: nullcontext(client))


@pytest.mark.parametrize("streaming", [False, True])
def test_shutdown_drains_inflight_provider_calls_and_rejects_new_borrows(
    monkeypatch: pytest.MonkeyPatch, streaming: bool
) -> None:
    from contextlib import contextmanager
    import threading
    import time

    adapters._reset_http_clients_for_testing()
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    entered = threading.Event()
    release = threading.Event()
    created = []
    errors: list[Exception] = []

    class _Client:
        def __init__(self, **_kwargs):
            self.closed = False
            self.close_count = 0
            created.append(self)

        @property
        def is_closed(self) -> bool:
            return self.closed

        def post(self, _url: str, **_kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test request was not released")
            return _Response(200, {"response": "finished"})

        def stream(self, *_args, **_kwargs):
            @contextmanager
            def _response():
                class _StreamResponse:
                    status_code = 200

                    def iter_lines(self):
                        entered.set()
                        if not release.wait(5):
                            raise TimeoutError("test stream was not released")
                        yield '{"response":"finished","done":false}'
                        yield '{"response":"","done":true}'

                yield _StreamResponse()

            return _response()

        def close(self) -> None:
            self.close_count += 1
            self.closed = True

    monkeypatch.setattr(adapters.httpx, "Client", _Client)

    def _request() -> None:
        try:
            adapter = adapters.OllamaAdapter()
            if streaming:
                list(adapter.stream(model="llama3", prompt="test", timeout_s=5.0))
            else:
                adapter.complete(model="llama3", prompt="test", timeout_s=5.0)
        except Exception as exc:
            errors.append(exc)

    request_thread = threading.Thread(target=_request)
    request_thread.start()
    assert entered.wait(1), "provider call did not acquire a transport"

    shutdown_done = threading.Event()

    def _shutdown() -> None:
        adapters.close_http_clients()
        shutdown_done.set()

    shutdown_thread = threading.Thread(target=_shutdown)
    shutdown_thread.start()
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        with adapters._HTTP_CLIENT_POOL._condition:
            if adapters._HTTP_CLIENT_POOL._draining:
                break
        time.sleep(0.005)
    with adapters._HTTP_CLIENT_POOL._condition:
        assert adapters._HTTP_CLIENT_POOL._draining
    assert not shutdown_done.is_set(), "shutdown closed a client before its active lease ended"
    with pytest.raises(RuntimeError, match="during shutdown"):
        adapters.start_http_clients()
    with pytest.raises(RuntimeError, match="shutting down"):
        with adapters._borrow_http_client(trust_environment=False):
            pass
    assert created and not created[0].closed

    release.set()
    request_thread.join(2)
    shutdown_thread.join(2)
    assert not request_thread.is_alive()
    assert not shutdown_thread.is_alive()
    assert shutdown_done.is_set()
    assert not errors, f"in-flight provider call failed during shutdown: {errors}"
    assert [client.close_count for client in created] == [1]
    adapters._reset_http_clients_for_testing()


def test_concurrent_close_waiter_does_not_close_new_lifespan_client(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import time

    adapters._reset_http_clients_for_testing()
    close_entered = threading.Event()
    release_close = threading.Event()
    errors: list[Exception] = []
    clients = []

    class _Client:
        def __init__(self, **_kwargs):
            self.closed = False
            clients.append(self)

        @property
        def is_closed(self) -> bool:
            return self.closed

        def close(self) -> None:
            close_entered.set()
            if not release_close.wait(5):
                raise TimeoutError("test client close was not released")
            self.closed = True

    monkeypatch.setattr(adapters.httpx, "Client", _Client)
    lease = adapters._borrow_http_client(trust_environment=False)
    lease.__enter__()
    lease_open = True
    waiter_entered = threading.Event()
    allow_waiter_return = threading.Event()
    completion: threading.Event | None = None

    class _GatedCompletion:
        def wait(self, timeout: float | None = None) -> bool:
            waiter_entered.set()
            active_completion = completion
            if active_completion is None or not active_completion.wait(timeout):
                return False
            return allow_waiter_return.wait(timeout)

    def _close() -> None:
        try:
            adapters.close_http_clients()
        except Exception as exc:
            errors.append(exc)

    first_close = threading.Thread(target=_close, daemon=True)
    second_close = threading.Thread(target=_close, daemon=True)
    try:
        first_close.start()
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            with adapters._HTTP_CLIENT_POOL._condition:
                if adapters._HTTP_CLIENT_POOL._closing:
                    completion = adapters._HTTP_CLIENT_POOL._close_complete
                    adapters._HTTP_CLIENT_POOL.__dict__["_close_complete"] = _GatedCompletion()
                    break
            time.sleep(0.005)
        assert completion is not None, "first shutdown did not claim a close generation"

        second_close.start()
        assert waiter_entered.wait(1), "second shutdown did not capture the active close generation"

        lease.__exit__(None, None, None)
        lease_open = False
        assert close_entered.wait(1), "first shutdown did not reach client.close() after lease release"
        release_close.set()
        assert completion.wait(1), "first shutdown did not publish completion"
        adapters.start_http_clients()
        with adapters._borrow_http_client(trust_environment=False) as reopened_client:
            assert reopened_client is not clients[0]
            assert not reopened_client.closed
        allow_waiter_return.set()
        first_close.join(2)
        second_close.join(2)
        assert not first_close.is_alive()
        assert not second_close.is_alive(), "close waiter remained blocked after its generation completed"
        assert not errors
        assert clients[0].closed
        assert not reopened_client.closed, "an old close waiter closed a new lifespan transport"
    finally:
        if lease_open:
            lease.__exit__(None, None, None)
        release_close.set()
        allow_waiter_return.set()
        if first_close.ident is not None:
            first_close.join(2)
        if second_close.ident is not None:
            second_close.join(2)
    adapters.close_http_clients()
    adapters._reset_http_clients_for_testing()


# ── reason codes drive fall-through, so they are asserted ────────────────────


@pytest.mark.parametrize(
    ("status", "reason", "falls_through"),
    [
        (429, "rate_limited", True),
        (500, "server_error", True),
        (503, "server_error", True),
        (401, "provider_unavailable", True),
        (403, "provider_unavailable", True),
        (400, "bad_request", False),
        (422, "bad_request", False),
    ],
)
def test_http_status_maps_to_the_right_reason(status: int, reason: str, falls_through: bool) -> None:
    """A credential fault is a leg that cannot serve; a malformed request is an answer.

    401 falls through because a second vendor CAN answer the same question. 400
    does not, because it will be rejected identically -- retrying it launders one
    failure into a slower one.
    """
    from ai.gateway.chain import should_fall_through

    mapped = adapters.reason_for_status(status)
    assert mapped == reason
    assert should_fall_through(mapped) is falls_through


@pytest.mark.parametrize(
    ("exc", "reason"),
    [
        (httpx.ConnectTimeout("t"), "timeout"),
        (httpx.ReadTimeout("t"), "timeout"),
        (httpx.ConnectError("c"), "connection_error"),
        (httpx.RemoteProtocolError("p"), "connection_error"),
    ],
)
def test_transport_exceptions_map_to_retryable_reasons(exc: Exception, reason: str) -> None:
    from ai.gateway.chain import should_fall_through

    mapped = adapters.reason_for_exception(exc)
    assert mapped == reason
    assert should_fall_through(mapped) is True


def test_an_unrecognised_exception_does_not_pretend_to_be_a_timeout() -> None:
    """An unknown fault is labelled adapter_error, never misreported as timeout."""
    assert adapters.reason_for_exception(ValueError("something else")) == "adapter_error"


# ── the credential never leaves ───────────────────────────────────────────────


def test_a_failure_message_never_carries_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-ant-do-not-leak"  # pragma: allowlist secret
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)

    def _post(*_a, **_kw):
        raise httpx.ConnectError("connection refused")

    _install_fake_transport(monkeypatch, _post)

    with pytest.raises(ProviderError) as raised:
        adapters.AnthropicAdapter().complete(model="claude-opus-5", prompt="hi", timeout_s=1.0)
    assert secret not in str(raised.value)
    assert raised.value.reason == "connection_error"


# ── the adapters parse what their vendor actually returns ─────────────────────


def test_the_anthropic_adapter_reads_content_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")  # pragma: allowlist secret
    _install_fake_transport(
        monkeypatch,
        lambda *_a, **_kw: _Response(
            200,
            {
                "content": [{"type": "text", "text": "ranging"}, {"type": "thinking", "text": "ignored"}],
                "usage": {"input_tokens": 11, "output_tokens": 5},
            },
        ),
    )
    result = adapters.AnthropicAdapter().complete(model="claude-opus-5", prompt="regime?", timeout_s=5.0)
    assert result.text == "ranging"
    assert (result.tokens_in, result.tokens_out) == (11, 5)


def test_the_ollama_adapter_reads_its_own_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    _install_fake_transport(
        monkeypatch,
        lambda *_a, **_kw: _Response(200, {"response": "ranging"}),
    )
    result = adapters.OllamaAdapter().complete(model="llama3", prompt="regime?", timeout_s=5.0)
    assert result.text == "ranging"
    assert result.cost_usd == 0.0, "local inference has no vendor bill"


def test_an_empty_completion_is_a_failure_not_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty string would be cached, charged for, and acted on as a decision."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")  # pragma: allowlist secret
    _install_fake_transport(monkeypatch, lambda *_a, **_kw: _Response(200, {"content": [], "usage": {}}))
    with pytest.raises(ProviderError) as raised:
        adapters.AnthropicAdapter().complete(model="claude-opus-5", prompt="regime?", timeout_s=5.0)
    assert raised.value.reason == "empty_completion"


# ── pricing must not under-count ──────────────────────────────────────────────


def test_a_priced_model_is_charged_at_its_rate() -> None:
    cost = adapters.estimate_cost("claude-opus-5", tokens_in=1_000_000, tokens_out=0)
    assert cost == pytest.approx(adapters.PRICING["claude-opus-5"][0])


def test_claude_haiku_4_5_pricing_does_not_under_count() -> None:
    """Pins the 2026-12-17 Anthropic docs rate ($1 / $5 per MTok, up from $0.80 / $4)."""
    assert adapters.PRICING["claude-haiku-4-5-20251001"] == (1.0, 5.0)
    cost = adapters.estimate_cost("claude-haiku-4-5-20251001", tokens_in=1_000_000, tokens_out=1_000_000)
    assert cost == pytest.approx(6.0)


def test_an_unpriced_model_is_charged_conservatively_not_free() -> None:
    """Charging 0.00 for an unpriced model makes the ceiling stop measuring spend.

    The safe direction for a money control is to over-estimate: the worst case
    is a call refused early, not a budget silently exceeded.
    """
    cost = adapters.estimate_cost("some-new-model", tokens_in=1_000_000, tokens_out=0)
    assert cost > 0
    assert cost >= max(rate[0] for rate in adapters.PRICING.values())


def test_local_inference_is_free_at_any_size() -> None:
    assert adapters.estimate_cost("llama3", tokens_in=10_000_000, tokens_out=10_000_000, provider="ollama") == 0.0


# ── only credentialed vendors are offered to the gateway ─────────────────────


def test_build_providers_offers_only_what_is_credentialed(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "OLLAMA_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    assert adapters.build_providers() == {}

    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")  # pragma: allowlist secret
    built = adapters.build_providers()
    assert set(built) == {"anthropic"}
    assert hasattr(built["anthropic"], "complete")


def test_an_adapter_bug_behaves_the_same_however_it_surfaces() -> None:
    """One fault, one behaviour.

    `GatewayClient` catches an unexpected adapter exception and advances to the
    next leg. The same bug wrapped in a ProviderError must do the same thing --
    otherwise whether the chain continues depends on how the adapter happened to
    report its own crash.
    """
    from ai.gateway.chain import should_fall_through

    assert should_fall_through("adapter_error") is True


# ── embeddings go through the same door ───────────────────────────────────────


def test_the_openai_adapter_embeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "k")  # pragma: allowlist secret
    _install_fake_transport(
        monkeypatch,
        lambda *_a, **_kw: _Response(
            200,
            {"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}], "usage": {"prompt_tokens": 4}},
        ),
    )
    result = adapters.OpenAIAdapter().embed(model="text-embedding-3-large", texts=["a", "b"], timeout_s=5.0)
    assert result.vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert result.dimensions == 2


def test_an_embedding_adapter_refuses_an_empty_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """A zero-length vector silently poisons every similarity search that reads it."""
    monkeypatch.setenv("OPENAI_API_KEY", "k")  # pragma: allowlist secret
    _install_fake_transport(monkeypatch, lambda *_a, **_kw: _Response(200, {"data": []}))
    with pytest.raises(ProviderError) as raised:
        adapters.OpenAIAdapter().embed(model="text-embedding-3-large", texts=["a"], timeout_s=5.0)
    assert raised.value.reason == "empty_completion"


def test_anthropic_has_no_embeddings_api_and_says_so() -> None:
    """Reported as "this leg cannot serve", so the chain moves on rather than failing."""
    with pytest.raises(ProviderError) as raised:
        adapters.AnthropicAdapter().embed(model="claude-opus-5", texts=["a"], timeout_s=5.0)
    assert raised.value.reason == "provider_unavailable"

    from ai.gateway.chain import should_fall_through

    assert should_fall_through(raised.value.reason) is True


def test_embeddings_are_charged_and_audited(monkeypatch: pytest.MonkeyPatch) -> None:
    """The budget and the record are the point of routing embeddings here at all."""
    from ai.gateway import audit, budget
    from ai.gateway.client import GatewayClient
    from ai.gateway import chain

    budget.reset_for_testing()
    audit.reset_for_testing()
    monkeypatch.setattr(chain, "_stored_config", lambda: {"llm_local_only": False})

    class _Embedder:
        def embed(self, *, model: str, texts: list[str], timeout_s: float) -> object:
            return adapters.EmbeddingResult(
                vectors=[[0.1] * 3 for _ in texts], tokens_in=7, cost_usd=0.25, dimensions=3
            )

    client = GatewayClient(providers={"openai": cast(Any, _Embedder())})
    result = client.embed_sync(["a", "b"], operator="op-embed")

    assert result.dimensions == 3
    assert len(result.vectors) == 2
    assert budget.spent("op-embed") == pytest.approx(0.25)
    record = audit.records()[-1]
    assert record["role"] == "embedding"
    assert record["served_by"] == "openai"
    assert "prompt" not in record and record["prompt_sha256"]
