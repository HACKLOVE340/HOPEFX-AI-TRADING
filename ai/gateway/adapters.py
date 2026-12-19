# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The vendor adapters — the only code in this repository that talks to a model.

The gateway existed before this module and nothing reached a vendor through it:
routing, budget, fall-through and audit were all built around a `Provider`
protocol that only tests implemented, while `api/brain.py` and
`brain/llm_agent.py` called Anthropic, OpenAI and Ollama inline. Controls that
are real and bypassed are this audit's signature defect, so the adapters live
here and the callers were moved onto them.

Two decisions carry most of the weight:

**The reason code.** `chain.should_fall_through` obeys it exactly. A 401 is
mapped to `provider_unavailable` and DOES fall through -- a leg that cannot
authenticate cannot serve, and a second vendor can answer the same question. A
400 is mapped to `bad_request` and does NOT -- the request is malformed and
every leg will reject it identically, so retrying launders one failure into a
slower one. An exception this module does not recognise is `adapter_error`,
never a guessed "timeout", so telemetry does not mislabel a bug as latency
(`chain.should_fall_through` still advances to the next leg so a wrapped
`ProviderError("adapter_error")` matches an uncaught adapter exception).

**Pricing errs high.** An unpriced model is charged at the highest known rate
rather than at zero. A ceiling that under-counts is not a ceiling, and the worst
case of over-estimating is a call refused early -- which is the safe direction
for a control that exists to stop money leaving.

No adapter returns, logs, or embeds its credential. Failures carry the vendor's
status and our reason code, never the key that authenticated the request.
"""

from __future__ import annotations

import json as _json
import logging
import os
import re
from contextlib import contextmanager
from collections.abc import Iterator
from dataclasses import dataclass
from http import HTTPStatus
import threading
from types import MappingProxyType
from typing import Any, Final
import httpx
from ai.gateway.client import ProviderError

logger = logging.getLogger(__name__)

# Provider adapters are rebuilt for each gateway call. Keep the underlying
# transports process-scoped so HTTP keep-alive connections survive those
# short-lived adapter objects. Separate pools preserve the existing egress
# policy: hosted vendors may honor configured proxies; Ollama never does.
#: Seconds shutdown waits for in-flight provider requests before closing anyway.
_SHUTDOWN_DRAIN_TIMEOUT_S: float = 10.0


class _HttpClientPool:
    """Bounded shared clients with leases so shutdown cannot cut off a call."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._clients: dict[bool, httpx.Client] = {}
        self._active_borrows = 0
        self._draining = False
        self._closing = False
        self._closed = False
        self._close_complete = threading.Event()
        self._close_complete.set()

    @contextmanager
    def borrow(self, *, trust_environment: bool) -> Iterator[httpx.Client]:
        with self._condition:
            if self._draining or self._closed:
                raise RuntimeError("AI provider HTTP transports are shutting down")
            client = self._clients.get(trust_environment)
            if client is None or client.is_closed:
                client = httpx.Client(
                    trust_env=trust_environment,
                    follow_redirects=False,
                    limits=httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=30.0),
                )
                self._clients[trust_environment] = client
            self._active_borrows += 1
        try:
            yield client
        finally:
            with self._condition:
                self._active_borrows -= 1
                if self._active_borrows == 0:
                    self._condition.notify_all()

    def start(self) -> None:
        """Reopen a fully drained pool for a new application lifespan."""
        with self._condition:
            if self._active_borrows or self._closing or (self._draining and not self._closed):
                raise RuntimeError("cannot start provider HTTP transports during shutdown")
            if self._closed:
                self._draining = False
                self._closed = False

    def close(self) -> None:
        """Reject new borrows, wait for requests/streams, then close once."""
        with self._condition:
            if self._closed:
                return
            if self._closing:
                close_complete = self._close_complete
                clients = None
            else:
                # Claim this shutdown generation before waiting for active
                # leases. Concurrent closers capture this event immediately;
                # they must not wake later and close a pool reopened by start().
                self._draining = True
                self._closing = True
                close_complete = threading.Event()
                self._close_complete = close_complete
                # Bounded drain: an abandoned stream must not hang process shutdown.
                drained = self._condition.wait_for(
                    lambda: self._active_borrows == 0,
                    timeout=_SHUTDOWN_DRAIN_TIMEOUT_S,
                )
                if not drained:
                    logger.warning(
                        "ai.gateway.adapters: %d provider request(s) still open after %.1fs; closing transports",
                        self._active_borrows,
                        _SHUTDOWN_DRAIN_TIMEOUT_S,
                    )
                clients = list(self._clients.values())
                self._clients.clear()
        if clients is None:
            close_complete.wait()
            return
        try:
            for client in clients:
                try:
                    client.close()
                except Exception as exc:
                    logger.warning("ai.gateway.adapters: shared HTTP transport close failed (%s)", type(exc).__name__)
        finally:
            with self._condition:
                self._closing = False
                self._closed = True
                self._condition.notify_all()
                close_complete.set()

    def reset_for_testing(self) -> None:
        """Reset terminal shutdown state between isolated unit-test cases."""
        with self._condition:
            if self._active_borrows or self._closing:
                raise RuntimeError("cannot reset a provider pool with active borrows or shutdown")
            clients = list(self._clients.values())
            self._clients.clear()
            self._draining = False
            self._closed = False
        for client in clients:
            client.close()


_HTTP_CLIENT_POOL = _HttpClientPool()


def _borrow_http_client(*, trust_environment: bool):
    """Lease a process transport for the full request or stream lifetime."""
    return _HTTP_CLIENT_POOL.borrow(trust_environment=trust_environment)


def _reset_http_clients_for_testing() -> None:
    _HTTP_CLIENT_POOL.reset_for_testing()


def start_http_clients() -> None:
    """Allow provider requests for a new application lifespan."""
    _HTTP_CLIENT_POOL.start()


def close_http_clients() -> None:
    """Drain in-flight requests/streams and close transports at shutdown."""
    _HTTP_CLIENT_POOL.close()


DEFAULT_MAX_TOKENS: Final = 2048

# ── sampling support, declared per adapter (ai/gateway/sampling.py) ───────────
#
# field -> highest value the adapter may send (None: no bound beyond the
# request's own validation). A field an adapter does not name is never sent to
# it and is reported `unsupported`. Declarations are conservative on purpose:
# a vendor 400 maps to `bad_request`, an ANSWER that halts the chain, so one
# field a chain model rejects would stop every leg behind it.
#
# * Anthropic: claude-opus-5 and claude-sonnet-5 in the default chain refuse
#   non-default temperature/top_p with a 400 (Anthropic's own model notes);
#   the Messages API takes no seed. Only the output limit is declared.
# * OpenAI (gpt-5.5) and Google (gemini-3.x): whether these chain models
#   accept temperature, top_p or seed has NOT been verified here (the vendor
#   documentation was not reachable from this environment), so they are not
#   declared. GoogleAdapter still maps all four onto `generationConfig`, so
#   widening its declaration later is a one-line change with evidence.
# * The OpenAI-compatible table (Moonshot, Qwen, DeepSeek, Mistral, Groq, xAI,
#   OpenRouter, Together): ranges and seed support differ per vendor and have
#   not been verified, so only the output limit is declared.
# * Ollama `options` takes temperature, top_p, seed and num_predict.
_OUTPUT_LIMIT_ONLY: Final = MappingProxyType({"max_tokens": None})
_FULL_SAMPLING: Final = MappingProxyType({"temperature": 2.0, "top_p": None, "seed": None, "max_tokens": None})


def _max_tokens(sampling: Any) -> int:
    """The output limit to send: the request's when it set one, else the default."""
    if sampling and sampling.get("max_tokens") is not None:
        return int(sampling["max_tokens"])
    return DEFAULT_MAX_TOKENS


# HTTP status boundaries, named so the mapping below reads as the decision it is.
_TOO_MANY_REQUESTS: Final = 429
_SERVER_ERROR: Final = 500
_CLIENT_ERROR: Final = 400
_AUTH_FAILURES: Final = (401, 403)

#: USD per million tokens: (input, output). Rates are data and go stale; the
#: catalogue in docs/ai/MODEL_CATALOGUE.md carries the review date, and an
#: unpriced model is charged at the highest rate here rather than at zero.
PRICING: Final[dict[str, tuple[float, float]]] = {
    "claude-opus-5": (15.0, 75.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-haiku-4-5-20251001": (1.0, 5.0),
    "gpt-5.5": (10.0, 30.0),
    "gemini-3.1-pro": (2.50, 10.0),
    "gemini-3.5-flash": (0.30, 2.50),
    "text-embedding-3-large": (0.13, 0.0),
    "gemini-embedding": (0.15, 0.0),
}

#: Anthropic prompt-cache multipliers relative to base input token price.
#: Reads are 0.025x on Fable/Mythos 5.1-5.2, 0.05x on Opus/Sonnet 5.5, and 0.1x
#: on all other models; writes are 1.25x (5-minute TTL) or 2.0x (1-hour TTL).
_CACHE_READ_MULTIPLIERS: Final[dict[str, float]] = {
    "claude-fable-5-2": 0.025,
    "claude-mythos-5-2": 0.025,
    "claude-fable-5-1": 0.025,
    "claude-mythos-5-1": 0.025,
    "claude-opus-5-5": 0.05,
    "claude-sonnet-5-5": 0.05,
}
_DEFAULT_CACHE_READ_MULTIPLIER: Final[float] = 0.1
_CACHE_WRITE_MULTIPLIERS: Final[dict[str, float]] = {"5m": 1.25, "1h": 2.0}

#: Providers billed by someone else's hardware. Local inference has no vendor
#: bill, so charging it against a spend ceiling would refuse calls that cost
#: nothing.
FREE_PROVIDERS: Final[frozenset[str]] = frozenset({"ollama"})


@dataclass(frozen=True)
class EmbeddingResult:
    """What the gateway reads off an embeddings answer."""

    vectors: list[list[float]]
    tokens_in: int = 0
    cost_usd: float = 0.0
    dimensions: int = 0


@dataclass(frozen=True)
class StreamChunk:
    """One piece of an answer that is still arriving.

    Text and usage travel together because the vendors interleave them: OpenAI
    sends usage in a final frame with no content, Anthropic sends input tokens
    first and output tokens last. Summing both fields across the stream gives
    the same numbers `AdapterResult` carries, which is what the budget charges
    and the audit records — a streamed call must cost what a buffered one costs.
    """

    text: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


@dataclass(frozen=True)
class AdapterResult:
    """What the gateway reads off a provider's answer."""

    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


# ── reason mapping ────────────────────────────────────────────────────────────


def reason_for_status(status: int) -> str:
    """Map an HTTP status to a reason code `should_fall_through` understands."""
    if status == _TOO_MANY_REQUESTS:
        return "rate_limited"
    if status >= _SERVER_ERROR:
        return "server_error"
    if status in _AUTH_FAILURES:
        # A credential fault is a leg that cannot serve, not an answer about the
        # question. Falling through reaches a vendor that can answer it.
        return "provider_unavailable"
    if status >= _CLIENT_ERROR:
        return "bad_request"
    return "server_error"


def reason_for_exception(exc: BaseException) -> str:
    """Map a transport exception to a reason code.

    Anything unrecognised is labelled `adapter_error` rather than guessed as
    `"timeout"`. `chain.should_fall_through` includes `adapter_error` in
    `_TRANSPORT_FAILURES` so a wrapped adapter fault advances to the next leg
    just like an uncaught adapter exception, while staying distinct in logs and
    metrics.
    """
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.TransportError):
        return "connection_error"
    return "adapter_error"


def estimate_cost(
    model: str,
    *,
    tokens_in: int,
    tokens_out: int,
    provider: str = "",
    cache_read_tokens: int = 0,
    cache_creation_tokens: int = 0,
    cache_write_ttl: str = "5m",
) -> float:
    """USD for a call. Unpriced models are charged high, never free.

    `cache_read_tokens` and `cache_creation_tokens` are additive to uncached
    `tokens_in` (matching Anthropic's Messages API usage fields) and priced
    against the model's base input rate with Anthropic's multipliers.
    """
    if cache_write_ttl not in _CACHE_WRITE_MULTIPLIERS:
        raise ValueError(
            f"unsupported cache_write_ttl {cache_write_ttl!r}; expected one of {sorted(_CACHE_WRITE_MULTIPLIERS)}"
        )
    if cache_read_tokens < 0 or cache_creation_tokens < 0:
        raise ValueError("cache token counts must be non-negative")
    if provider in FREE_PROVIDERS:
        return 0.0
    rates = PRICING.get(model)
    if rates is None:
        # Conservative: the highest rate we know of. Under-counting spend is the
        # failure mode that matters; over-counting only refuses a call early.
        rates = (
            max(rate[0] for rate in PRICING.values()),
            max(rate[1] for rate in PRICING.values()),
        )
        logger.warning(
            "ai.gateway.adapters: %r is not in PRICING; charging at the highest known rate. "
            "Add it to PRICING and to docs/ai/MODEL_CATALOGUE.md.",
            model,
        )
    total = (tokens_in / 1_000_000) * rates[0] + (tokens_out / 1_000_000) * rates[1]
    if cache_read_tokens:
        read_mult = _CACHE_READ_MULTIPLIERS.get(model, _DEFAULT_CACHE_READ_MULTIPLIER)
        total += (cache_read_tokens / 1_000_000) * rates[0] * read_mult
    if cache_creation_tokens:
        total += (cache_creation_tokens / 1_000_000) * rates[0] * _CACHE_WRITE_MULTIPLIERS[cache_write_ttl]
    return total


def _raise_for_status(response: Any, *, provider: str, model: str, mapper: Any = None) -> None:
    status = int(getattr(response, "status_code", 0) or 0)
    if status >= _CLIENT_ERROR:
        # The vendor's body can echo the request; the status and our reason code
        # are enough to act on, and neither can carry the key.
        reason = (mapper or reason_for_status)(status)
        raise ProviderError(reason, provider=provider, model=model)


def _sse_payloads(lines: Iterator[str]) -> Iterator[dict]:
    """Decode `data:` frames from an SSE body, skipping what is not one.

    Keep-alive comments (`: ping`), blank separators, `event:` names and the
    OpenAI `[DONE]` sentinel are all normal traffic. A truncated or malformed
    frame is skipped rather than raised on: losing one delta is a worse answer,
    losing the whole answer to a stray byte is an outage.
    """
    for raw in lines:
        line = (raw or "").strip()
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if not body or body == "[DONE]":
            if body == "[DONE]":
                return
            continue
        try:
            payload = _json.loads(body)
        except ValueError:
            logger.debug("ai.gateway.adapters: skipped a malformed stream frame")
            continue
        if isinstance(payload, dict):
            yield payload


def _openai_stream_body(model: str, prompt: str) -> dict:
    """The streaming request body every OpenAI-format vendor takes.

    `stream_options.include_usage` is the only way usage arrives at all on this
    format — without it the final frame has no token counts and a streamed call
    would be charged zero, which is a spend ceiling that stops seeing spend.
    """
    return {
        "model": model,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def _openai_stream_chunks(payloads: Iterator[dict]) -> Iterator[StreamChunk]:
    """Decode OpenAI-format deltas. Shared by OpenAI and every compatible vendor."""
    for payload in payloads:
        choices = payload.get("choices") or []
        if choices:
            text = str((choices[0].get("delta", {}) or {}).get("content") or "")
            if text:
                yield StreamChunk(text=text)
        usage = payload.get("usage") or {}
        if usage:
            yield StreamChunk(
                tokens_in=int(usage.get("prompt_tokens", 0) or 0),
                tokens_out=int(usage.get("completion_tokens", 0) or 0),
            )


def _require_streamed(saw_text: bool, *, provider: str, model: str) -> None:
    """A stream that yielded no text is the streaming form of an empty answer.

    `_require_text` guards the buffered path for the same reason: an empty
    completion would be scanned clean, cached, charged for and shown to an
    operator as though the model had answered.
    """
    if not saw_text:
        raise ProviderError("empty_completion", provider=provider, model=model)


def _require_text(text: str, *, provider: str, model: str) -> str:
    if not text.strip():
        # An empty completion would be cached, charged for, and acted on as if
        # it were a decision.
        raise ProviderError("empty_completion", provider=provider, model=model)
    return text


# ── adapters ──────────────────────────────────────────────────────────────────


class _HttpAdapter:
    """Shared transport handling so each vendor only owns its own shapes."""

    provider: str = ""

    #: Whether this vendor can be handed an image. Defaults to False so a new
    #: adapter is skipped for vision rather than silently handed a prompt about
    #: a picture it cannot see — the same fail-closed default the tool bus uses
    #: for an unregistered tool. Opting in is one line; opting out by omission
    #: would be a confident answer about nothing.
    supports_images: bool = False

    #: Whether this vendor can SYNTHESISE an image. False by default, and no
    #: adapter sets it today: the gateway routes text and vision (image in), not
    #: text-to-image (image out). Declared here rather than left as prose so
    #: `/chat/capabilities` answers from the adapters instead of a constant, and
    #: so the day an image vendor is added the answer changes without a doc edit.
    supports_image_generation: bool = False

    #: Whether this vendor can hand its answer back in pieces. False by default
    #: for the same reason `supports_images` is: a vendor that has not been
    #: taught the wire format should be left on the buffered path, where it
    #: works, rather than handed a streaming request and asked to cope. The
    #: gateway degrades to `complete()` for these rather than skipping the leg.
    supports_streaming: bool = False
    #: Fail-closed capability flags for opt-in request features. A leg without
    #: `supports_system` is skipped when `ModelRequest.system` is non-empty so
    #: instructions are never dropped silently; `supports_prompt_cache` and
    #: `supports_thinking` gate optional vendor-specific hints.
    supports_system: bool = False
    supports_prompt_cache: bool = False
    supports_thinking: bool = False
    trust_environment: bool = True

    def max_output_tokens(self, model: str) -> int | None:
        """Known per-model maximum output tokens, or None when undeclared."""
        return None

    def _request_body_kwargs(self, headers: dict[str, str], payload: dict) -> dict[str, Any]:
        """Serialize request JSON; use canonical sorted keys on prompt-cache-capable providers."""
        if not self.supports_prompt_cache:
            return {"headers": headers, "json": payload}
        merged = dict(headers)
        if not any(k.lower() == "content-type" for k in merged):
            merged["content-type"] = "application/json"
        return {
            "headers": merged,
            "content": _json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        }

    def _stream_lines(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json: dict,
        timeout_s: float,
        model: str,
    ) -> Iterator[str]:
        """Yield response lines, mapping failures the way `_post` does.

        A stream can fail in two places rather than one: on the status, like any
        request, and part-way through the body, after the status said 200. The
        second is the interesting case — without this it surfaces as a SHORT
        ANSWER rather than as an error, and a short answer gets scanned, cached,
        charged for and rendered as though the model had finished speaking.
        """
        req_kwargs = self._request_body_kwargs(headers, json)
        try:
            with (
                _borrow_http_client(trust_environment=self.trust_environment) as client,
                client.stream("POST", url, timeout=timeout_s, **req_kwargs) as response,
            ):
                _raise_for_status(response, provider=self.provider, model=model, mapper=self.reason_for_status)
                yield from response.iter_lines()
        except ProviderError:
            raise
        except Exception as exc:
            reason = reason_for_exception(exc)
            # Not chained with `from exc`: the vendor exception's string can
            # contain the request headers, and those carry the key.
            logger.warning("ai.gateway.adapters: %s stream failed (%s)", self.provider, reason)
            raise ProviderError(reason, provider=self.provider, model=model) from None

    def _post(self, url: str, *, headers: dict[str, str], json: dict, timeout_s: float, model: str) -> Any:
        req_kwargs = self._request_body_kwargs(headers, json)
        try:
            with _borrow_http_client(trust_environment=self.trust_environment) as client:
                response = client.post(url, timeout=timeout_s, **req_kwargs)
        except ProviderError:
            raise
        except Exception as exc:
            reason = reason_for_exception(exc)
            # Deliberately not chained with `from exc`: the vendor exception's
            # string can contain the request headers, and those carry the key.
            logger.warning("ai.gateway.adapters: %s transport failure (%s)", self.provider, reason)
            raise ProviderError(reason, provider=self.provider, model=model) from None
        _raise_for_status(response, provider=self.provider, model=model, mapper=self.reason_for_status)
        return response

    def reason_for_status(self, status: int) -> str:
        """This vendor's reading of an HTTP status. Shared unless a vendor says otherwise."""
        return reason_for_status(status)

    def embed(self, *, model: str, texts: list[str], timeout_s: float) -> EmbeddingResult:
        """Vendors without an embeddings API report a leg that cannot serve.

        `provider_unavailable` rather than an error, so the chain moves to a
        vendor that CAN embed instead of failing the request -- which is what
        api/brain.py used to do by hand, with an inline `if OPENAI_API_KEY`.
        """
        raise ProviderError("provider_unavailable", provider=self.provider, model=model)

    #: A cheap, side-effect-free endpoint that proves the credential works.
    probe_url: str = ""

    def probe_headers(self) -> dict[str, str]:
        return {}

    def probe(self, *, timeout_s: float = 5.0) -> tuple[bool, str]:
        """(reachable, detail). A real request, not a config read.

        `GET /models/health` used to answer `provider_call: not_performed` --
        a health check that never checked. What it costs is one list call; what
        it buys is the difference between "a key is set" and "the key works".
        """
        if not self.probe_url:
            return False, f"{self.provider} exposes no probe endpoint"
        try:
            with _borrow_http_client(trust_environment=self.trust_environment) as client:
                response = client.get(self.probe_url, headers=self.probe_headers(), timeout=timeout_s)
        except Exception as exc:
            # The vendor exception can echo request headers; report our reason.
            return False, f"{self.provider} unreachable ({reason_for_exception(exc)})"
        status = int(getattr(response, "status_code", 0) or 0)
        if status == HTTPStatus.OK:
            return True, ""
        return False, f"{self.provider} returned HTTP {status} ({reason_for_status(status)})"


def _require_vectors(vectors: list[list[float]], *, provider: str, model: str) -> list[list[float]]:
    if not vectors or not any(vectors):
        # A zero-length vector poisons every similarity search that reads it,
        # silently, and long after the call that produced it.
        raise ProviderError("empty_completion", provider=provider, model=model)
    return vectors


_ANTHROPIC_VERSION_RE: Final[re.Pattern[str]] = re.compile(r"^claude-(opus|sonnet|haiku)-(\d+)(?:-(\d{1,2}))?(?:-|$)")
_CLAUDE_V4_0: Final[tuple[int, int]] = (4, 0)
_CLAUDE_V4_1: Final[tuple[int, int]] = (4, 1)
_CLAUDE_V4_5: Final[tuple[int, int]] = (4, 5)
_CLAUDE_V4_6: Final[tuple[int, int]] = (4, 6)
_ANTHROPIC_MAX_OUT_32K: Final[int] = 32_000
_ANTHROPIC_MAX_OUT_64K: Final[int] = 64_000
_ANTHROPIC_MAX_OUT_128K: Final[int] = 128_000
_ANTHROPIC_ADAPTIVE_ONLY: Final[frozenset[str]] = frozenset({"adaptive"})
_ANTHROPIC_ENABLED_ONLY: Final[frozenset[str]] = frozenset({"enabled"})
_ANTHROPIC_BOTH_THINKING: Final[frozenset[str]] = frozenset({"adaptive", "enabled"})
_ANTHROPIC_EFFORT_4_5: Final[frozenset[str]] = frozenset({"low", "medium", "high"})
_ANTHROPIC_EFFORT_4_6: Final[frozenset[str]] = frozenset({"low", "medium", "high", "max"})
_ANTHROPIC_EFFORT_FULL: Final[frozenset[str]] = frozenset({"low", "medium", "high", "xhigh", "max"})


def _anthropic_model_caps(model: str) -> tuple[int | None, frozenset[str], frozenset[str]]:
    """Return ``(max_output_tokens, thinking_modes, effort_levels)`` for a Claude ID.

    Per Anthropic's Models Overview, Thinking, and Effort documentation
    (reviewed 2026-12-17): Claude 4.0–4.5 accept only ``enabled`` (rejecting
    ``adaptive`` with HTTP 400), Claude 4.6 and ``claude-mythos-preview``
    accept both ``adaptive`` and ``enabled`` (and effort ``low``–``max``,
    without ``xhigh``), and Claude 4.7+/5.x/Fable/Mythos 5+ accept only
    ``adaptive`` (rejecting ``enabled`` with HTTP 400) with all five effort
    levels. Unrecognised or pre-4 model IDs fail closed for thinking/effort and
    leave max output undeclared (``None``).
    """
    name = model.strip().lower()
    if name == "claude-mythos-preview" or name.startswith("claude-mythos-preview-"):
        return (None, _ANTHROPIC_BOTH_THINKING, _ANTHROPIC_EFFORT_4_6)
    if name.startswith(("claude-fable-", "claude-mythos-")):
        return (None, _ANTHROPIC_ADAPTIVE_ONLY, _ANTHROPIC_EFFORT_FULL)
    match = _ANTHROPIC_VERSION_RE.match(name)
    if match is None:
        return (None, frozenset(), frozenset())
    tier, major_s, minor_s = match.groups()
    # The regex restricts `minor_s` to 1–2 digits so snapshot dates (e.g. 20250514) stay skipped.
    version = (int(major_s), int(minor_s) if minor_s is not None else 0)
    if version < _CLAUDE_V4_0:
        return (None, frozenset(), frozenset())
    if version <= _CLAUDE_V4_5:
        max_out = _ANTHROPIC_MAX_OUT_32K if (tier == "opus" and version <= _CLAUDE_V4_1) else _ANTHROPIC_MAX_OUT_64K
        efforts = _ANTHROPIC_EFFORT_4_5 if (tier == "opus" and version == _CLAUDE_V4_5) else frozenset()
        return (max_out, _ANTHROPIC_ENABLED_ONLY, efforts)
    if version == _CLAUDE_V4_6:
        return (_ANTHROPIC_MAX_OUT_128K, _ANTHROPIC_BOTH_THINKING, _ANTHROPIC_EFFORT_4_6)
    return (_ANTHROPIC_MAX_OUT_128K, _ANTHROPIC_ADAPTIVE_ONLY, _ANTHROPIC_EFFORT_FULL)


class AnthropicAdapter(_HttpAdapter):
    provider = "anthropic"
    url = "https://api.anthropic.com/v1/messages"
    probe_url = "https://api.anthropic.com/v1/models"
    supports_images = True
    supports_streaming = True
    supports_system = True
    supports_prompt_cache = True
    supports_thinking = True
    sampling_support = _OUTPUT_LIMIT_ONLY

    def max_output_tokens(self, model: str) -> int | None:
        """Documented maximum output tokens for `model`, or None if unrecognised."""
        return _anthropic_model_caps(model)[0]

    def accepts_thinking(self, model: str, mode: str) -> bool:
        """Whether `model` accepts ``thinking.type == mode`` without HTTP 400."""
        return mode in _anthropic_model_caps(model)[1]

    def accepts_effort(self, model: str, effort: str) -> bool:
        """Whether `model` accepts ``output_config.effort == effort``."""
        return effort in _anthropic_model_caps(model)[2]

    def probe_headers(self) -> dict[str, str]:
        return {"x-api-key": os.getenv("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01"}

    @staticmethod
    def _content_blocks(prompt: str, images: tuple[Any, ...]) -> Any:
        """Anthropic's message content: a bare string, or a block array.

        The image block goes BEFORE the text block — that is the order the API
        expects, and the order that reads correctly to the model ("here is an
        image; now here is what I want you to do with it").

        With no images this returns the plain string the text path has always
        sent, so nothing about non-vision calls changes.
        """
        if not images:
            return prompt
        blocks: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": img.media_type, "data": img.data_b64},
            }
            for img in images
        ]
        blocks.append({"type": "text", "text": prompt})
        return blocks

    @staticmethod
    def _cache_control(prompt_cache: str) -> dict[str, str]:
        if prompt_cache == "5m":
            return {"type": "ephemeral"}
        if prompt_cache == "1h":
            return {"type": "ephemeral", "ttl": "1h"}
        raise ValueError(f"unsupported prompt_cache TTL {prompt_cache!r}; expected '5m' or '1h'")

    @classmethod
    def _request_body(
        cls,
        *,
        model: str,
        prompt: str,
        images: tuple[Any, ...] = (),
        sampling: dict[str, Any] | None = None,
        stream: bool = False,
        system: str = "",
        prompt_cache: str | None = None,
        thinking: dict[str, Any] | None = None,
        effort: str | None = None,
    ) -> dict[str, Any]:
        """Build a Messages API body; defaults match the legacy payload exactly."""
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": _max_tokens(sampling),
            "messages": [{"role": "user", "content": cls._content_blocks(prompt, images)}],
        }
        if stream:
            body["stream"] = True
        cache_control = cls._cache_control(prompt_cache) if prompt_cache is not None else None
        if system:
            # Attach the breakpoint to the static system prefix so varying user
            # prompts do not pay the cache-write multiplier on every call.
            body["system"] = (
                [{"type": "text", "text": system, "cache_control": cache_control}]
                if cache_control is not None
                else system
            )
        elif cache_control is not None:
            body["cache_control"] = cache_control
        if thinking is not None:
            body["thinking"] = dict(thinking)
        if effort is not None:
            body["output_config"] = {"effort": effort}
        return body

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        timeout_s: float,
        images: tuple[Any, ...] = (),
        sampling: dict[str, Any] | None = None,
        system: str = "",
        prompt_cache: str | None = None,
        thinking: dict[str, Any] | None = None,
        effort: str | None = None,
    ) -> AdapterResult:
        ttl = prompt_cache if prompt_cache is not None else "5m"
        response = self._post(
            self.url,
            headers={
                "x-api-key": os.getenv("ANTHROPIC_API_KEY", ""),
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=self._request_body(
                model=model,
                prompt=prompt,
                images=images,
                sampling=sampling,
                system=system,
                prompt_cache=prompt_cache,
                thinking=thinking,
                effort=effort,
            ),
            timeout_s=timeout_s,
            model=model,
        )
        data = response.json()
        text = "".join(block.get("text", "") for block in data.get("content", []) or [] if block.get("type") == "text")
        usage = data.get("usage", {}) or {}
        tokens_in = int(usage.get("input_tokens", 0) or 0)
        tokens_out = int(usage.get("output_tokens", 0) or 0)
        cache_read = max(0, int(usage.get("cache_read_input_tokens", 0) or 0))
        cache_creation = max(0, int(usage.get("cache_creation_input_tokens", 0) or 0))
        return AdapterResult(
            text=_require_text(text, provider=self.provider, model=model),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=estimate_cost(
                model,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                provider=self.provider,
                cache_read_tokens=cache_read,
                cache_creation_tokens=cache_creation,
                cache_write_ttl=ttl,
            ),
            cache_read_tokens=cache_read,
            cache_creation_tokens=cache_creation,
        )

    def stream(
        self,
        *,
        model: str,
        prompt: str,
        timeout_s: float,
        images: tuple[Any, ...] = (),
        system: str = "",
        prompt_cache: str | None = None,
    ) -> Iterator[StreamChunk]:
        """Anthropic SSE: `message_start` carries input and cache tokens,
        `content_block_delta` (`text_delta` only) carries text, `message_delta`
        carries output tokens at the end."""
        lines = self._stream_lines(
            self.url,
            headers={
                "x-api-key": os.getenv("ANTHROPIC_API_KEY", ""),
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=self._request_body(
                model=model,
                prompt=prompt,
                images=images,
                stream=True,
                system=system,
                prompt_cache=prompt_cache,
            ),
            timeout_s=timeout_s,
            model=model,
        )
        saw_text = False
        for payload in _sse_payloads(lines):
            kind = payload.get("type")
            if kind == "message_start":
                usage = (payload.get("message", {}) or {}).get("usage", {}) or {}
                yield StreamChunk(
                    tokens_in=int(usage.get("input_tokens", 0) or 0),
                    cache_read_tokens=max(0, int(usage.get("cache_read_input_tokens", 0) or 0)),
                    cache_creation_tokens=max(0, int(usage.get("cache_creation_input_tokens", 0) or 0)),
                )
            elif kind == "content_block_delta":
                delta = payload.get("delta", {}) or {}
                if delta.get("type") == "text_delta":
                    text = str(delta.get("text", "") or "")
                    if text:
                        saw_text = True
                        yield StreamChunk(text=text)
            elif kind == "message_delta":
                usage = payload.get("usage", {}) or {}
                yield StreamChunk(tokens_out=int(usage.get("output_tokens", 0) or 0))
        _require_streamed(saw_text, provider=self.provider, model=model)


class OpenAIAdapter(_HttpAdapter):
    provider = "openai"
    url = "https://api.openai.com/v1/chat/completions"
    probe_url = "https://api.openai.com/v1/models"
    supports_images = True
    supports_streaming = True
    sampling_support = _OUTPUT_LIMIT_ONLY

    def max_output_tokens(self, model: str) -> int | None:
        """Documented maximum output tokens for `model`, or None if unrecognised."""
        name = model.strip().lower()
        if name == "gpt-5.5" or name.startswith("gpt-5.5-"):
            return 128_000
        return None

    def probe_headers(self) -> dict[str, str]:
        return {"authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"}

    @staticmethod
    def _content_blocks(prompt: str, images: tuple[Any, ...]) -> Any:
        """OpenAI's content array, which is NOT Anthropic's.

        The two differ in a way that is easy to get wrong by copying: OpenAI
        takes `{"type": "image_url", "image_url": {"url": "data:<mime>;base64,<b64>"}}`,
        a data URI in a nested object, where Anthropic takes a `source` object
        with the media type and raw base64 as separate fields. Sending either
        vendor the other's shape is a rejected request at cost.
        """
        if not images:
            return prompt
        blocks: list[dict[str, Any]] = [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{img.media_type};base64,{img.data_b64}"},
            }
            for img in images
        ]
        blocks.append({"type": "text", "text": prompt})
        return blocks

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        timeout_s: float,
        images: tuple[Any, ...] = (),
        sampling: dict[str, Any] | None = None,
    ) -> AdapterResult:
        response = self._post(
            self.url,
            headers={
                "authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": _max_tokens(sampling),
                "messages": [{"role": "user", "content": self._content_blocks(prompt, images)}],
            },
            timeout_s=timeout_s,
            model=model,
        )
        data = response.json()
        choices = data.get("choices") or []
        text = (choices[0].get("message", {}) or {}).get("content", "") if choices else ""
        usage = data.get("usage", {}) or {}
        tokens_in = int(usage.get("prompt_tokens", 0) or 0)
        tokens_out = int(usage.get("completion_tokens", 0) or 0)
        return AdapterResult(
            text=_require_text(text or "", provider=self.provider, model=model),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=estimate_cost(model, tokens_in=tokens_in, tokens_out=tokens_out, provider=self.provider),
        )

    def stream(
        self, *, model: str, prompt: str, timeout_s: float, images: tuple[Any, ...] = ()
    ) -> Iterator[StreamChunk]:
        body = _openai_stream_body(model, prompt)
        if images:
            body["messages"] = [{"role": "user", "content": self._content_blocks(prompt, images)}]
        lines = self._stream_lines(
            self.url,
            headers={
                "authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}",
                "content-type": "application/json",
            },
            json=body,
            timeout_s=timeout_s,
            model=model,
        )
        saw_text = False
        for chunk in _openai_stream_chunks(_sse_payloads(lines)):
            saw_text = saw_text or bool(chunk.text)
            yield chunk
        _require_streamed(saw_text, provider=self.provider, model=model)

    def embed(self, *, model: str, texts: list[str], timeout_s: float) -> EmbeddingResult:
        response = self._post(
            "https://api.openai.com/v1/embeddings",
            headers={
                "authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}",
                "content-type": "application/json",
            },
            json={"model": model, "input": texts},
            timeout_s=timeout_s,
            model=model,
        )
        data = response.json()
        vectors = [list(item.get("embedding") or []) for item in data.get("data") or []]
        vectors = _require_vectors(vectors, provider=self.provider, model=model)
        tokens_in = int((data.get("usage") or {}).get("prompt_tokens", 0) or 0)
        return EmbeddingResult(
            vectors=vectors,
            tokens_in=tokens_in,
            cost_usd=estimate_cost(model, tokens_in=tokens_in, tokens_out=0, provider=self.provider),
            dimensions=len(vectors[0]),
        )


class GoogleAdapter(_HttpAdapter):
    provider = "google"
    probe_url = "https://generativelanguage.googleapis.com/v1beta/models"
    supports_images = True
    supports_streaming = True
    #: Output limit only until temperature/topP/seed are verified for the chain's
    #: Gemini models (see `_OUTPUT_LIMIT_ONLY`).
    sampling_support = _OUTPUT_LIMIT_ONLY

    def max_output_tokens(self, model: str) -> int | None:
        """Documented maximum output tokens for `model` (Gemini API docs, 2026-12-17)."""
        name = model.strip().lower()
        if name in {"gemini-3.1-pro", "gemini-3.5-flash"} or name.startswith(("gemini-3.1-pro-", "gemini-3.5-flash-")):
            return 65_536
        return None

    def probe_headers(self) -> dict[str, str]:
        return {"x-goog-api-key": os.getenv("GOOGLE_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")}

    @staticmethod
    def _parts(prompt: str, images: tuple[Any, ...]) -> list[dict[str, Any]]:
        """Gemini's `parts` array — a third distinct shape.

        `inline_data` with `mime_type` and `data`, where Anthropic uses
        `source`/`media_type` and OpenAI uses a data URI. Image first, for the
        same reason as the others.
        """
        parts: list[dict[str, Any]] = [
            {"inline_data": {"mime_type": img.media_type, "data": img.data_b64}} for img in images
        ]
        parts.append({"text": prompt})
        return parts

    @staticmethod
    def _generation_config(sampling: dict[str, Any] | None) -> dict[str, Any]:
        """Gemini's names for the fields the gateway sent; {} when none."""
        names = {"temperature": "temperature", "seed": "seed", "top_p": "topP", "max_tokens": "maxOutputTokens"}
        return {wire: sampling[field] for field, wire in names.items() if sampling and field in sampling}

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        timeout_s: float,
        images: tuple[Any, ...] = (),
        sampling: dict[str, Any] | None = None,
    ) -> AdapterResult:
        key = os.getenv("GOOGLE_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")
        body: dict[str, Any] = {"contents": [{"parts": self._parts(prompt, images)}]}
        config = self._generation_config(sampling)
        if config:
            body["generationConfig"] = config
        response = self._post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key, "content-type": "application/json"},
            json=body,
            timeout_s=timeout_s,
            model=model,
        )
        data = response.json()
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content", {}) or {}).get("parts") or []) if candidates else []
        text = "".join(part.get("text", "") for part in parts)
        usage = data.get("usageMetadata", {}) or {}
        tokens_in = int(usage.get("promptTokenCount", 0) or 0)
        tokens_out = int(usage.get("candidatesTokenCount", 0) or 0)
        return AdapterResult(
            text=_require_text(text, provider=self.provider, model=model),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=estimate_cost(model, tokens_in=tokens_in, tokens_out=tokens_out, provider=self.provider),
        )

    def stream(
        self, *, model: str, prompt: str, timeout_s: float, images: tuple[Any, ...] = ()
    ) -> Iterator[StreamChunk]:
        """Gemini SSE. A different endpoint and `alt=sse`, otherwise the same
        candidates/parts shape the buffered path reads."""
        key = os.getenv("GOOGLE_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")
        lines = self._stream_lines(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse",
            headers={"x-goog-api-key": key, "content-type": "application/json"},
            json={"contents": [{"parts": self._parts(prompt, images)}]},
            timeout_s=timeout_s,
            model=model,
        )
        saw_text = False
        for payload in _sse_payloads(lines):
            candidates = payload.get("candidates") or []
            if candidates:
                parts = (candidates[0].get("content", {}) or {}).get("parts") or []
                text = "".join(str(part.get("text", "") or "") for part in parts)
                if text:
                    saw_text = True
                    yield StreamChunk(text=text)
            usage = payload.get("usageMetadata") or {}
            if usage:
                yield StreamChunk(
                    tokens_in=int(usage.get("promptTokenCount", 0) or 0),
                    tokens_out=int(usage.get("candidatesTokenCount", 0) or 0),
                )
        _require_streamed(saw_text, provider=self.provider, model=model)


#: Ollama model families that accept images. Matched on the name before the tag
#: (`llava:13b` -> `llava`). A fallback for servers too old to report
#: capabilities from `/api/show`; the server's own answer wins when it has one.
OLLAMA_VISION_FAMILIES: Final[frozenset[str]] = frozenset(
    {
        "llava",
        "llava-llama3",
        "llava-phi3",
        "bakllava",
        "llama3.2-vision",
        "llama4",
        "moondream",
        "minicpm-v",
        "qwen2.5vl",
        "qwen2-vl",
        "gemma3",
        "granite3.2-vision",
        "mistral-small3.1",
        "mistral-small3.2",
    }
)


#: Same context window on every call: Ollama reloads the model, and drops its KV
#: cache, when num_ctx changes between requests (measured effect: see
#: ``ai/assistant/latency.py``). ``OLLAMA_NUM_CTX`` overrides it.
_DEFAULT_NUM_CTX = 4096
#: Longest streamed answer by default, so a slow CPU host finishes inside the
#: chat deadline. ``OLLAMA_NUM_PREDICT`` overrides it; ``0`` removes the cap.
_DEFAULT_STREAM_NUM_PREDICT = 400
_DEFAULT_KEEP_ALIVE = "30m"


def _local_default_num_ctx() -> int:
    return _DEFAULT_NUM_CTX


def _ollama_base() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


class OllamaAdapter(_HttpAdapter):
    provider = "ollama"
    # A proxy inherited from the process can receive the entire local prompt.
    trust_environment = False

    #: The request goes to a model running on this machine; there is no third
    #: party that could retain it. This is the one posture the code can assert
    #: without repeating a vendor's promise back as if it were a measurement.
    retention_posture = "zero"

    #: Ollama `options` takes all four. A server can still ignore them (the
    #: local shim this sandbox runs fixes temperature 0 and seed 0 itself);
    #: the gateway reports what it sent, not what the server did.
    sampling_support = _FULL_SAMPLING

    @property
    def probe_url(self) -> str:  # type: ignore[override]
        return _ollama_base() + "/api/tags"

    #: Model names the last successful probe listed, or None before one has.
    #: The probe already fetches `/api/tags`; reading its body costs nothing
    #: and turns "the server is up" into "this model is on the server".
    last_listed: tuple[str, ...] | None = None

    def probe(self, *, timeout_s: float = 5.0) -> tuple[bool, str]:
        try:
            with _borrow_http_client(trust_environment=self.trust_environment) as client:
                response = client.get(self.probe_url, headers=self.probe_headers(), timeout=timeout_s)
        except Exception as exc:
            return False, f"{self.provider} unreachable ({reason_for_exception(exc)})"
        status = int(getattr(response, "status_code", 0) or 0)
        if status != HTTPStatus.OK:
            return False, f"{self.provider} returned HTTP {status} ({reason_for_status(status)})"
        try:
            listed = response.json().get("models") or []
            OllamaAdapter.last_listed = tuple(
                str(item.get("name") or item.get("model") or "") for item in listed if isinstance(item, dict)
            )
        except Exception:  # an odd body is still a server that answered
            OllamaAdapter.last_listed = None
        return True, ""

    supports_streaming = True

    #: The VENDOR can carry an image; whether a given MODEL can see is
    #: `accepts_images`. Ollama serves text-only and multimodal models from one
    #: endpoint, and a text-only model handed an image ignores it and answers
    #: anyway — a confident description of a picture it never saw. So the
    #: gateway asks per model, and this flag only says the question is worth
    #: asking.
    supports_images = True

    #: model -> whether it sees. Class-level so one `/api/show` per model per
    #: process, not one per request. Cleared by tests.
    _capability_cache: dict[str, bool] = {}

    @staticmethod
    def _family(model: str) -> str:
        return (model or "").split(":", 1)[0].strip().lower()

    def _show_capabilities(self, model: str) -> tuple[str, ...] | None:
        """What the server says this model can do, or None if it will not say.

        `POST /api/show` returns `capabilities` (e.g. ["completion", "vision"])
        on current Ollama. Older servers omit it; an unreachable server raises —
        both are "no measurement", and the name list decides instead.
        """
        try:
            # Same transport rule as every other Ollama request: no proxy from
            # the process environment (`trust_environment = False`).
            with _borrow_http_client(trust_environment=False) as client:
                response = client.post(f"{_ollama_base()}/api/show", json={"model": model}, timeout=3.0)
        except Exception as exc:
            logger.debug("ai.gateway.adapters: ollama /api/show unavailable (%s)", reason_for_exception(exc))
            return None
        if int(getattr(response, "status_code", 0) or 0) != HTTPStatus.OK:
            return None
        try:
            caps = response.json().get("capabilities")
        except Exception:
            return None
        if not isinstance(caps, list):
            return None
        return tuple(str(c).lower() for c in caps)

    def accepts_images(self, model: str) -> bool:
        """Whether `model` on this server can actually see an image.

        Precedence: the server's own capability report, then an operator's
        explicit `OLLAMA_VISION_MODELS`, then the known multimodal families.
        Unknown means no — skipping a leg costs a fallback, handing a picture
        to a blind model costs a wrong answer.
        """
        key = (model or "").strip().lower()
        if key in self._capability_cache:
            return self._capability_cache[key]
        reported = self._show_capabilities(model)
        if reported is not None:
            sees = "vision" in reported
        else:
            declared = {
                self._family(name) for name in (os.getenv("OLLAMA_VISION_MODELS", "") or "").split(",") if name.strip()
            }
            family = self._family(model)
            sees = family in declared or family in OLLAMA_VISION_FAMILIES
        self._capability_cache[key] = sees
        return sees

    @staticmethod
    def _body(
        model: str,
        prompt: str,
        *,
        stream: bool,
        images: tuple[Any, ...],
        sampling: dict[str, Any] | None = None,
        default_num_predict: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"model": model, "prompt": prompt, "stream": stream}
        # CPU-only Ollama can generate only a few tokens per second in this
        # sandbox. Without an explicit ceiling, Ollama's default completion
        # length can outlive the chat route's 90-second deadline and the UI
        # receives a partial stream. Keep the limit configurable so a
        # GPU-backed deployment can raise it without changing code.
        options: dict[str, int] = {}
        for env_name, option_name in (("OLLAMA_NUM_PREDICT", "num_predict"), ("OLLAMA_NUM_CTX", "num_ctx")):
            raw = os.getenv(env_name, "").strip()
            if raw:
                try:
                    value = int(raw)
                except ValueError:
                    logger.warning("ai.gateway.adapters: ignoring invalid %s=%r", env_name, raw)
                else:
                    if value > 0:
                        options[option_name] = value
        # A request's own sampling fields override the deployment defaults,
        # except that `max_tokens` (Ollama's `num_predict`) may only LOWER an
        # OLLAMA_NUM_PREDICT the operator set: that ceiling exists so a slow CPU
        # host finishes inside the chat route's deadline.
        # The same num_ctx on every call (Ollama reloads the model and drops its
        # KV cache when it changes between requests), and a default output cap
        # for the streaming chat path only; both are overridden by the env.
        options.setdefault("num_ctx", _local_default_num_ctx())
        if default_num_predict and "num_predict" not in options and not (os.getenv("OLLAMA_NUM_PREDICT") or "").strip():
            options["num_predict"] = default_num_predict
        if sampling and sampling.get("max_tokens") is not None:
            ceiling = options.get("num_predict")
            wanted = int(sampling["max_tokens"])
            options["num_predict"] = wanted if ceiling is None else min(wanted, ceiling)
        for field_name, option_name in (
            ("temperature", "temperature"),
            ("seed", "seed"),
            ("top_p", "top_p"),
        ):
            if sampling and sampling.get(field_name) is not None:
                options[option_name] = sampling[field_name]
        if options:
            body["options"] = options
        # Ollama unloads a model 5 minutes after its last call; the next chat
        # then pays a cold load and a cold prefill. Keep it resident by default.
        keep_alive = os.getenv("OLLAMA_KEEP_ALIVE", "").strip() or _DEFAULT_KEEP_ALIVE
        if keep_alive.lower() not in ("default", "none"):
            body["keep_alive"] = int(keep_alive) if keep_alive.lstrip("-").isdigit() else keep_alive
        if images:
            # Ollama takes raw base64 strings, no data-URL prefix and no media
            # type. The server sniffs the format itself.
            body["images"] = [image.data_b64 for image in images]
        return body

    def reason_for_status(self, status: int) -> str:
        """A model that is not pulled is a leg that cannot serve.

        Ollama answers HTTP 404 `model "x" not found, try pulling it first`.
        The shared mapping calls every 4xx `bad_request`, which is an ANSWER and
        halts the chain — so one unpulled local model stopped the fallback to
        every leg behind it. Here a 404 means the leg is unavailable, which is
        what it is.
        """
        if status == HTTPStatus.NOT_FOUND:
            logger.warning("ai.gateway.adapters: ollama has no such model pulled; falling through")
            return "provider_unavailable"
        return reason_for_status(status)

    def stream(
        self, *, model: str, prompt: str, timeout_s: float, images: tuple[Any, ...] = ()
    ) -> Iterator[StreamChunk]:
        """Ollama speaks newline-delimited JSON rather than SSE — one object per
        line, each with a `response` fragment, the last one carrying `done`."""
        base = _ollama_base()
        lines = self._stream_lines(
            f"{base}/api/generate",
            headers={"content-type": "application/json"},
            json=self._body(model, prompt, stream=True, images=images, default_num_predict=_DEFAULT_STREAM_NUM_PREDICT),
            timeout_s=timeout_s,
            model=model,
        )
        saw_text = False
        for raw in lines:
            line = (raw or "").strip()
            if not line:
                continue
            try:
                payload = _json.loads(line)
            except ValueError:
                logger.debug("ai.gateway.adapters: skipped a malformed ollama stream line")
                continue
            text = str(payload.get("response", "") or "")
            if text:
                saw_text = True
            # Local inference has no vendor bill, so token counts are reported
            # for the audit and cost stays zero — the same rule `complete` uses.
            yield StreamChunk(
                text=text,
                tokens_in=int(payload.get("prompt_eval_count", 0) or 0),
                tokens_out=int(payload.get("eval_count", 0) or 0),
            )
        _require_streamed(saw_text, provider=self.provider, model=model)

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        timeout_s: float,
        images: tuple[Any, ...] = (),
        sampling: dict[str, Any] | None = None,
    ) -> AdapterResult:
        base = _ollama_base()
        response = self._post(
            f"{base}/api/generate",
            headers={"content-type": "application/json"},
            json=self._body(model, prompt, stream=False, images=images, sampling=sampling),
            timeout_s=timeout_s,
            model=model,
        )
        data = response.json()
        return AdapterResult(
            text=_require_text(str(data.get("response", "")), provider=self.provider, model=model),
            # Token counts are reported for the audit even though the cost is
            # zero — the same rule the streaming path follows.
            tokens_in=int(data.get("prompt_eval_count", 0) or 0),
            tokens_out=int(data.get("eval_count", 0) or 0),
            # Local inference has no vendor bill. Charging it against a spend
            # ceiling would refuse calls that cost nothing.
            cost_usd=0.0,
        )

    def embed(self, *, model: str, texts: list[str], timeout_s: float) -> EmbeddingResult:
        base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        vectors: list[list[float]] = []
        for text in texts:
            response = self._post(
                f"{base}/api/embeddings",
                headers={"content-type": "application/json"},
                json={"model": model, "prompt": text},
                timeout_s=timeout_s,
                model=model,
            )
            vectors.append(list(response.json().get("embedding") or []))
        return EmbeddingResult(
            vectors=_require_vectors(vectors, provider=self.provider, model=model),
            cost_usd=0.0,
            dimensions=len(vectors[0]) if vectors else 0,
        )


class OpenAICompatibleAdapter(_HttpAdapter):
    #: Only zero when the base URL is this deployment's own endpoint, which the
    #: operator states with `AI_ZERO_RETENTION_PROVIDERS=openai_compatible`.
    #: Defaulting to zero here would attribute a self-hosted property to every
    #: vendor behind the same wire format.
    retention_posture = "standard"

    #: Output limit only: sampling ranges and seed support differ per vendor in
    #: this table and have not been checked (see `_OUTPUT_LIMIT_ONLY`).
    sampling_support = _OUTPUT_LIMIT_ONLY

    """Every vendor that speaks the OpenAI wire format, from one table.

    Moonshot (Kimi), Qwen, DeepSeek, Mistral, Groq, xAI, OpenRouter and Together
    all serve `POST {base}/chat/completions` and `GET {base}/models` with a
    bearer key, so they differ only in host and credential. Writing eight
    near-identical adapters would be eight places for the same bug.

    Subclasses set `provider`; the base URL and key come from
    `ai/gateway/vendors.py`, which lets a deployment point a vendor at its
    regional host without a code change.
    """

    provider = ""

    #: Every vendor in this table serves the OpenAI streaming format, so they
    #: inherit it rather than each re-implementing it — the same reason they
    #: share `complete`.
    supports_streaming = True

    def stream(self, *, model: str, prompt: str, timeout_s: float) -> Iterator[StreamChunk]:
        lines = self._stream_lines(
            f"{self._base}/chat/completions",
            headers={
                "authorization": f"Bearer {self._key()}",
                "content-type": "application/json",
            },
            json=_openai_stream_body(model, prompt),
            timeout_s=timeout_s,
            model=model,
        )
        saw_text = False
        for chunk in _openai_stream_chunks(_sse_payloads(lines)):
            saw_text = saw_text or bool(chunk.text)
            yield chunk
        _require_streamed(saw_text, provider=self.provider, model=model)

    @property
    def _base(self) -> str:
        from ai.gateway.vendors import resolve_base_url

        return resolve_base_url(self.provider)

    def _key(self) -> str:
        from ai.gateway.vendors import api_key

        return api_key(self.provider)

    @property
    def probe_url(self) -> str:  # type: ignore[override]
        return f"{self._base}/models"

    def probe_headers(self) -> dict[str, str]:
        return {"authorization": f"Bearer {self._key()}"}

    def complete(
        self, *, model: str, prompt: str, timeout_s: float, sampling: dict[str, Any] | None = None
    ) -> AdapterResult:
        response = self._post(
            f"{self._base}/chat/completions",
            headers={
                "authorization": f"Bearer {self._key()}",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": _max_tokens(sampling),
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout_s=timeout_s,
            model=model,
        )
        data = response.json()
        choices = data.get("choices") or []
        text = (choices[0].get("message", {}) or {}).get("content", "") if choices else ""
        usage = data.get("usage", {}) or {}
        tokens_in = int(usage.get("prompt_tokens", 0) or 0)
        tokens_out = int(usage.get("completion_tokens", 0) or 0)
        return AdapterResult(
            text=_require_text(text or "", provider=self.provider, model=model),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            # An unpriced model is charged at the highest known rate, never
            # free. Adding a vendor must not be a way to spend money the
            # budget cannot see.
            cost_usd=estimate_cost(model, tokens_in=tokens_in, tokens_out=tokens_out, provider=self.provider),
        )


def _openai_compatible_adapters() -> dict[str, type[_HttpAdapter]]:
    """One adapter class per row of the vendor table, built from the table.

    Generated rather than hand-written so `OPENAI_COMPATIBLE`, `CREDENTIAL_ENV`
    and `_ADAPTERS` cannot disagree about which vendors exist — a disagreement
    that would show up as a chain leg that is configurable and uncallable.
    """
    from ai.gateway.vendors import OPENAI_COMPATIBLE

    return {
        name: type(
            f"{name.capitalize()}Adapter",
            (OpenAICompatibleAdapter,),
            {"provider": name},
        )
        for name in OPENAI_COMPATIBLE
    }


_ADAPTERS: Final[dict[str, type[_HttpAdapter]]] = {
    "anthropic": AnthropicAdapter,
    "openai": OpenAIAdapter,
    "google": GoogleAdapter,
    "ollama": OllamaAdapter,
    **_openai_compatible_adapters(),
}


def build_providers() -> dict[str, Any]:
    """One adapter per credentialed vendor.

    A vendor with no credential is omitted rather than offered and failed: the
    gateway SKIPS a leg whose provider is absent, so an unconfigured deployment
    reads as unconfigured instead of as a failing one.
    """
    from ai.gateway import providers as reachability

    built = {name: cls() for name, cls in _ADAPTERS.items() if reachability.is_credentialed(name)}

    # The local runtime is "credentialed" by an env var, but it is REACHED by
    # whether a server answers. `ai.gateway.chain` promotes the local leg on
    # the readiness probe — so when a server answers on the default address and
    # `OLLAMA_BASE_URL` is unset, the chain led with `ollama` while this map had
    # no adapter for it, and the gateway skipped the very leg it had just
    # promoted as `no_credentials`. Measured 2026-10-01: NoProviderAvailable on
    # a box whose only model was up and answering. Same probe, same seam, so the
    # two halves of the gateway cannot disagree about whether it exists.
    if "ollama" not in built:
        from ai.gateway.chain import _local_is_ready

        if _local_is_ready():
            built["ollama"] = OllamaAdapter()
    return built


__all__ = [
    "DEFAULT_MAX_TOKENS",
    "FREE_PROVIDERS",
    "PRICING",
    "AdapterResult",
    "EmbeddingResult",
    "StreamChunk",
    "AnthropicAdapter",
    "GoogleAdapter",
    "OllamaAdapter",
    "OpenAICompatibleAdapter",
    "OpenAIAdapter",
    "build_providers",
    "close_http_clients",
    "start_http_clients",
    "estimate_cost",
    "reason_for_exception",
    "reason_for_status",
]
