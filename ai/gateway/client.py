# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The single entry point for every model call.

Routing, timeouts, fall-through, budget and audit live here so that no caller
has to get them right individually. Before this, `api/brain.py` selected a
backend from environment variables, built the request inline, and turned any
failure into a 502 -- no second leg, no ceiling, and no record of what was
spent or which model answered.

Two rules are worth stating because they are easy to get backwards:

* **Budget is checked before the request is issued.** A ceiling enforced after
  the money is spent is a report, not a limit.
* **A refusal is an answer.** Transport failures advance to the next leg;
  guardrail rejections, refusals, budget denials and our own 4xx do not.
  Retrying a guardrail rejection on a second vendor defeats the guardrail, and
  retrying a budget denial defeats the ceiling. `ai.gateway.chain` owns that
  predicate; this module obeys it.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from typing import Any, Final, Protocol

from ai.cache.store import ResponseCache
from ai.gateway import audit, breakers, budget
from ai.gateway import retention, sampling
from ai.gateway.chain import LOCAL_PROVIDER, ChainLeg, resolve_chain, should_fall_through
from ai.guardrails.input import screen_input
from ai.guardrails.output import GuardrailViolation, StreamScanner, scan_output, validate_output

logger = logging.getLogger(__name__)

#: The last real attempt per (provider, model): what happened, how long it
#: took, and when. Read by `/api/chat/status` so readiness is a measurement,
#: not an assumption; nothing is generated to fill it. Names and timings only.
_LEG_OUTCOMES: dict[tuple[str, str], dict[str, Any]] = {}
_LEG_OUTCOMES_LOCK = threading.Lock()


def _note_attempts(attempts: list[dict[str, Any]]) -> None:
    now = time.monotonic()
    with _LEG_OUTCOMES_LOCK:
        for attempt in attempts:
            provider, model = attempt.get("provider"), attempt.get("model")
            if not provider or not model or attempt.get("skipped"):
                continue
            _LEG_OUTCOMES[(str(provider), str(model))] = {
                "reason": str(attempt.get("reason") or ""),
                "elapsed_ms": attempt.get("elapsed_ms"),
                "monotonic": now,
            }


def leg_outcomes() -> dict[tuple[str, str], dict[str, Any]]:
    """(provider, model) -> {reason, elapsed_ms, age_s} for the last attempt."""
    now = time.monotonic()
    with _LEG_OUTCOMES_LOCK:
        return {
            key: {
                "reason": value["reason"],
                "elapsed_ms": value["elapsed_ms"],
                "age_s": round(now - value["monotonic"], 1),
            }
            for key, value in _LEG_OUTCOMES.items()
        }


def reset_leg_outcomes() -> None:
    with _LEG_OUTCOMES_LOCK:
        _LEG_OUTCOMES.clear()


DEFAULT_TIMEOUT_S = 60.0

PROMPT_CACHE_TTLS: Final[frozenset[str]] = frozenset({"5m", "1h"})
THINKING_MODES: Final[frozenset[str]] = frozenset({"adaptive", "enabled"})
MIN_THINKING_BUDGET_TOKENS: Final[int] = 1024
EFFORT_LEVELS: Final[frozenset[str]] = frozenset({"low", "medium", "high", "xhigh", "max"})


def _hold_paid_attempt(
    operator: str,
    leg: ChainLeg,
    request: ModelRequest | None = None,
    *,
    texts: list[str] | None = None,
    cache_write_ttl: str | None = None,
) -> budget.Reservation | None:
    """Hold a conservative estimate before each paid vendor dispatch."""
    from ai.gateway.adapters import DEFAULT_MAX_TOKENS, FREE_PROVIDERS, estimate_cost

    if leg.provider in FREE_PROVIDERS:
        return None
    prompt = request.prompt if request is not None else "\n".join(texts or [])
    system_len = len(request.system) if request is not None and request.system else 0
    # Tokenizers differ; character count is a conservative floor and output is
    # bounded by at least DEFAULT_MAX_TOKENS (or a higher requested max_tokens,
    # never lowered so a leg that ignores max_tokens cannot under-reserve).
    # Operator estimates may be higher (e.g. for images) and are never reduced.
    tokens_in = max(1, len(prompt) + system_len)
    if request is not None:
        # Vendor vision tokenization varies with resolution and cropping; a
        # conservative 20k input tokens per accepted image reserves headroom
        # before any image bytes leave this service.
        tokens_in += 20_000 * len(request.images)
    if texts is not None:
        tokens_out = 0
    elif request is not None and request.max_tokens is not None:
        tokens_out = max(DEFAULT_MAX_TOKENS, request.max_tokens)
    else:
        tokens_out = DEFAULT_MAX_TOKENS
    if cache_write_ttl is not None:
        # Reserve the worst-case cold prompt-cache write multiplier upfront.
        floor_cost = estimate_cost(
            leg.model,
            tokens_in=0,
            tokens_out=tokens_out,
            provider=leg.provider,
            cache_creation_tokens=tokens_in,
            cache_write_ttl=cache_write_ttl,
        )
    else:
        floor_cost = estimate_cost(leg.model, tokens_in=tokens_in, tokens_out=tokens_out, provider=leg.provider)
    estimate = max(float(request.estimated_usd or 0.0) if request else 0.0, floor_cost, 0.000001)
    try:
        return budget.reserve(operator, estimate)
    except (RuntimeError, ValueError) as exc:
        raise BudgetExceeded(str(exc)) from exc


#: Decoded ceiling for one image, before base64 expansion.
#:
#: A phone camera hands back a 4K frame. Reading a chart off one costs several
#: times the tokens of a downscaled copy and returns no more detail than the
#: model can use, so the frame is downscaled at the edge and this refuses
#: anything that arrives past the limit anyway. Refused BEFORE dispatch, for the
#: same reason the budget is checked before the request is issued: a ceiling
#: enforced after the money is spent is a report.
MAX_IMAGE_BYTES = 5 * 1024 * 1024

#: What the vision chain's models actually accept. An unlisted type is refused
#: rather than forwarded and rejected by the vendor at cost.
SUPPORTED_IMAGE_TYPES: frozenset[str] = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif"},
)


@dataclass(frozen=True)
class ImageRef:
    """One image, base64-encoded, on its way to a vision model.

    Base64 rather than a path or a URL on purpose: a camera frame never touches
    disk (the UI promises exactly that), and a URL would have the vendor fetch
    something this platform has not seen.
    """

    media_type: str
    data_b64: str

    def __post_init__(self) -> None:
        if self.media_type not in SUPPORTED_IMAGE_TYPES:
            raise ValueError(
                f"unsupported image type {self.media_type!r}; expected one of {sorted(SUPPORTED_IMAGE_TYPES)}"
            )
        if not self.data_b64:
            raise ValueError("an image needs data")
        # base64 is 4 characters per 3 bytes; compare decoded size so the limit
        # means what it says.
        approx_bytes = (len(self.data_b64) * 3) // 4
        if approx_bytes > MAX_IMAGE_BYTES:
            raise ValueError(f"image is {approx_bytes} bytes, over the {MAX_IMAGE_BYTES} limit; downscale it first")

    def digest(self) -> str:
        """Content hash, for the cache key. Never the bytes themselves."""
        return hashlib.sha256(self.data_b64.encode("ascii", "ignore")).hexdigest()


class GatewayError(RuntimeError):
    """Base for every gateway failure."""


class BudgetExceeded(GatewayError):
    """A ceiling refused the call before it was issued."""


class NoProviderAvailable(GatewayError):
    """Every leg of the chain failed, or none could be reached."""


class ProviderError(GatewayError):
    """One leg failed. `reason` decides whether the next leg is tried."""

    def __init__(self, reason: str, *, provider: str = "", model: str = "") -> None:
        super().__init__(f"{provider or 'provider'} failed: {reason}")
        self.reason, self.provider, self.model = reason, provider, model


@dataclass(frozen=True)
class ModelRequest:
    role: str = "reasoning"
    prompt: str = ""
    timeout_s: float = DEFAULT_TIMEOUT_S
    estimated_usd: float = 0.0
    #: Opaque fingerprint of the state the question is asked against (open
    #: positions, config, regime). It is part of the cache key: the same prompt
    #: asked under different state is a different question, and an answer
    #: computed under old state must never be served against new state.
    tool_state: str = ""
    #: Images for the `vision` role. Empty for every text call, so the text path
    #: is byte-for-byte what it was.
    images: tuple[ImageRef, ...] = ()
    #: A caller can require fresher evidence than the cache's TTL. An aged
    #: entry then misses and takes the ordinary live model path.
    max_cache_age_s: float | None = None
    #: Risk-sensitive callers can require durable audit acknowledgement before
    #: any answer is released. The default preserves legacy best-effort calls.
    require_durable_audit: bool = False
    #: Sampling controls (`ai/gateway/sampling.py`). None leaves the vendor's
    #: default in place and the request byte-for-byte what it was. A set field
    #: reaches only the legs whose adapter declares it; the rest are reported
    #: `unsupported` in `ModelResponse.sampling` and the audit record.
    temperature: float | None = None
    top_p: float | None = None
    seed: int | None = None
    #: Output token limit (`sampling.MAX_TOKENS_CEILING`). When omitted,
    #: adapters use `DEFAULT_MAX_TOKENS`; when raised above it,
    #: `_hold_paid_attempt` reserves the requested amount before dispatch.
    max_tokens: int | None = None
    #: Optional system prompt. Screened for credentials, included in the cache
    #: key and paid-call input reservation, and never dropped silently: legs
    #: that do not declare `supports_system = True` are skipped.
    system: str = ""
    #: Opt-in provider prompt-cache TTL ("5m" or "1h"). Forwarded only to legs
    #: declaring `supports_prompt_cache = True`; ignored on fallback legs as an
    #: economy hint rather than a correctness dependency.
    prompt_cache: str | None = None
    #: Opt-in extended/adaptive thinking ("adaptive" or "enabled"). Forwarded
    #: only to legs declaring `supports_thinking = True`; if such an adapter
    #: also defines `accepts_thinking(model, mode)` and rejects `thinking_mode`
    #: (e.g. Claude <=4.5 on "adaptive" or Claude >=4.7/5.x on "enabled"), the
    #: leg is skipped instead of risking a terminal HTTP 400.
    thinking_mode: str | None = None
    #: Required when `thinking_mode == "enabled"`: integer >= 1024 and strictly
    #: less than the effective `max_tokens`.
    thinking_budget_tokens: int | None = None
    #: Opt-in reasoning effort ("low", "medium", "high", "xhigh", "max").
    #: Forwarded only to legs declaring `supports_thinking = True` whose
    #: optional `accepts_effort(model, effort)` permits the requested level.
    effort: str | None = None
    #: Which of N samples this is. Part of the cache key, so N samples are never
    #: served as one cached answer. Never sent to a vendor.
    sample_index: int = 0
    #: The most one leg may spend while a later leg could still answer
    #: (owner decision 2026-12-07: a slow model hands over to the next). On a
    #: stream it bounds the wait for the first token and between tokens, never
    #: a splice: after the first token there is no fall-through. None leaves
    #: one request-wide deadline, exactly as before; the last dispatchable leg
    #: always gets all the time that remains.
    leg_timeout_s: float | None = None

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise ValueError("a model request needs a prompt")
        # Every text call to every provider passes through here, so this is the
        # boundary where "no secret reaches a model" stops being a claim about a
        # vault and becomes a check on the thing that is actually sent. Fails
        # closed: the caller redacts, the request does not proceed.
        from ai.gateway.credential_guard import assert_no_credentials

        assert_no_credentials(self.prompt)
        if not isinstance(self.system, str):
            raise TypeError("system must be a string")
        if self.system:
            assert_no_credentials(self.system)
        if self.prompt_cache is not None:
            if not isinstance(self.prompt_cache, str):
                raise TypeError("prompt_cache must be a string or None")
            if self.prompt_cache not in PROMPT_CACHE_TTLS:
                raise ValueError(f"prompt_cache must be one of {sorted(PROMPT_CACHE_TTLS)}, got {self.prompt_cache!r}")
        if self.thinking_mode is not None:
            if not isinstance(self.thinking_mode, str):
                raise TypeError("thinking_mode must be a string or None")
            if self.thinking_mode not in THINKING_MODES:
                raise ValueError(f"thinking_mode must be one of {sorted(THINKING_MODES)}, got {self.thinking_mode!r}")
        if self.effort is not None:
            if not isinstance(self.effort, str):
                raise TypeError("effort must be a string or None")
            if self.effort not in EFFORT_LEVELS:
                raise ValueError(f"effort must be one of {sorted(EFFORT_LEVELS)}, got {self.effort!r}")
        if not isinstance(self.require_durable_audit, bool):
            raise TypeError("require_durable_audit must be boolean")
        if self.max_cache_age_s is not None and (not math.isfinite(self.max_cache_age_s) or self.max_cache_age_s < 0):
            raise ValueError("max_cache_age_s must be finite and non-negative")
        if self.leg_timeout_s is not None and (not math.isfinite(self.leg_timeout_s) or self.leg_timeout_s <= 0):
            raise ValueError("leg_timeout_s must be finite and positive")
        sampling.validate(
            temperature=self.temperature,
            top_p=self.top_p,
            seed=self.seed,
            max_tokens=self.max_tokens,
            sample_index=self.sample_index,
        )
        if self.thinking_mode == "enabled":
            if isinstance(self.thinking_budget_tokens, bool) or not isinstance(self.thinking_budget_tokens, int):
                raise TypeError("thinking_budget_tokens must be an integer when thinking_mode='enabled'")
            from ai.gateway.adapters import DEFAULT_MAX_TOKENS

            effective_max = self.max_tokens if self.max_tokens is not None else DEFAULT_MAX_TOKENS
            if self.thinking_budget_tokens < MIN_THINKING_BUDGET_TOKENS:
                raise ValueError(f"thinking_budget_tokens must be at least {MIN_THINKING_BUDGET_TOKENS}")
            if self.thinking_budget_tokens >= effective_max:
                raise ValueError(
                    f"thinking_budget_tokens ({self.thinking_budget_tokens}) must be less than "
                    f"max_tokens ({effective_max})"
                )
        elif self.thinking_budget_tokens is not None:
            raise ValueError("thinking_budget_tokens requires thinking_mode='enabled'")

    def thinking_payload(self) -> dict[str, Any] | None:
        """Anthropic-shaped `thinking` object, or None when unset."""
        if self.thinking_mode is None:
            return None
        if self.thinking_mode == "adaptive":
            return {"type": "adaptive"}
        return {"type": "enabled", "budget_tokens": self.thinking_budget_tokens}

    def image_fingerprint(self) -> str:
        """A stable digest of the attached images, or "" when there are none.

        Part of the cache key. Without it the key is prompt + model +
        tool_state, so two different camera frames asked "what is this?" hash
        identically and the second is served the FIRST frame's reading — a
        confident answer about an image nobody looked at. That is the same
        class of defect as serving an hour-old market view against new
        positions, which is why `tool_state` exists.
        """
        if not self.images:
            return ""
        return hashlib.sha256("|".join(i.digest() for i in self.images).encode()).hexdigest()


@dataclass(frozen=True)
class ModelResponse:
    text: str
    provider: str
    model: str
    latency_ms: float
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    attempts: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    #: True when this answer was served from the response cache. A cached
    #: answer costs nothing and charges nothing; callers that report spend
    #: need to be able to tell the two apart.
    cached: bool = False
    cache_age_s: float | None = None
    downgraded_from: str | None = None
    downgrade_reason: str | None = None
    provider_call_ms: float | None = None
    time_to_first_chunk_ms: float | None = None
    generation_after_first_chunk_ms: float | None = None
    output_tokens_per_second: float | None = None
    execution_path: str = "buffered"
    #: What the request asked for, what the serving leg was sent, and what it
    #: was not sent and why. Empty when the request set no sampling field.
    sampling: dict[str, Any] = field(default_factory=dict)
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


class Provider(Protocol):
    """What the gateway needs from a vendor adapter."""

    def complete(self, *, model: str, prompt: str, timeout_s: float) -> Any: ...


def breaker_key(leg: ChainLeg) -> str:
    """Which circuit breaker a leg reports to.

    A hosted vendor is one service: when it is down, every model it serves is
    down. Local models are not: the owner's own import can be unpulled or too
    slow while a stock model on the same server answers, so each local model
    has its own breaker. Keyed on the provider alone, four bad turns on one
    local model took every local model out of rotation.
    """
    return f"{leg.provider}:{leg.model}" if leg.provider == LOCAL_PROVIDER else leg.provider


#: Seconds a HOSTED leg may use while a later leg can still answer, for a
#: request that set a per-leg cap (chat). A hosted API that is up answers in a
#: few seconds; one that hangs (blackholed host, DNS stall) otherwise spends the
#: whole per-leg cap -- 60 s, three hosted legs in a row -- before the local
#: model is tried. ``CHAT_HOSTED_FIRST_BYTE_S`` overrides; 0 removes the cap.
DEFAULT_HOSTED_LEG_CAP_S = 12.0


def hosted_leg_cap_s() -> float | None:
    raw = (os.getenv("CHAT_HOSTED_FIRST_BYTE_S", "") or "").strip()
    if not raw:
        return DEFAULT_HOSTED_LEG_CAP_S
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_HOSTED_LEG_CAP_S
    return value if math.isfinite(value) and value > 0 else None


def _leg_budget(request: ModelRequest, remaining: float, has_next: bool, leg: ChainLeg | None = None) -> float:
    """Seconds this leg may use: the per-leg cap only while a later leg can answer."""
    if request.leg_timeout_s is None or not has_next:
        return remaining
    cap = float(request.leg_timeout_s)
    if leg is not None and leg.provider != LOCAL_PROVIDER:
        hosted = hosted_leg_cap_s()
        if hosted is not None:
            cap = min(cap, hosted)
    return min(remaining, cap)


def _leg_sees_images(provider: Any, model: str) -> bool:
    """Whether this leg — vendor AND model — can be handed an image.

    `supports_images` answers for the vendor. Some vendors (Ollama) serve blind
    and sighted models from one endpoint, so an adapter may also answer per
    model through `accepts_images(model)`. A blind leg is skipped, never handed
    a picture: a text model asked "what is this?" answers anyway, about nothing.
    """
    if not getattr(provider, "supports_images", False):
        return False
    per_model = getattr(provider, "accepts_images", None)
    if callable(per_model):
        try:
            return bool(per_model(model))
        except Exception as exc:  # a capability probe must never fail the call
            logger.warning("ai.gateway: could not tell whether %s sees images (%s); skipping it", model, exc)
            return False
    return True


def _leg_permits_retention(provider_key: str, provider: Any) -> tuple[bool, str]:
    """Whether a prompt may be sent to this leg under the retention requirement.

    Mirrors `_leg_sees_images`: a leg that cannot honour the requirement is
    SKIPPED and named, never used with the requirement quietly dropped. The
    policy itself lives in `ai/gateway/retention.py` so the routing status and
    the enforcement cannot disagree.
    """
    try:
        return retention.permits(provider_key, provider)
    except Exception as exc:  # a policy probe must never become a bypass
        logger.warning("ai.gateway: retention posture unreadable for %s (%s); skipping it", provider_key, exc)
        return False, "retention_unknown"


def _cache_is_permitted() -> bool:
    """Whether the shared response cache may hold this deployment's answers.

    Under a zero-retention requirement the cache is the one place this platform
    would keep an answer verbatim, so it is bypassed in both directions: nothing
    is served from it and nothing is written to it. Serving a stored answer under
    a requirement about not storing answers would be the requirement failing at
    home.
    """
    return not retention.is_required()


def _leg_accepts_thinking(provider: Any, model: str, mode: str) -> bool:
    """Whether a thinking-capable leg accepts `mode` without HTTP 400.

    Mirrors `_leg_sees_images`: when an adapter exposes `accepts_thinking(model,
    mode)`, an incompatible model (such as Claude <=4.5 for `adaptive` or Claude
    >=4.7/5.x for `enabled`) returns False so the caller falls through instead
    of hitting a terminal `bad_request`.
    """
    if not getattr(provider, "supports_thinking", False):
        return False
    per_model = getattr(provider, "accepts_thinking", None)
    if callable(per_model):
        try:
            return bool(per_model(model, mode))
        except Exception as exc:  # a capability probe must never fail the call
            logger.warning(
                "ai.gateway: could not tell whether %s accepts thinking_mode=%s (%s); skipping it",
                model,
                mode,
                exc,
            )
            return False
    return True


def _leg_accepts_effort(provider: Any, model: str, effort: str) -> bool:
    """Whether a thinking-capable leg accepts `effort` without HTTP 400."""
    if not getattr(provider, "supports_thinking", False):
        return False
    per_model = getattr(provider, "accepts_effort", None)
    if callable(per_model):
        try:
            return bool(per_model(model, effort))
        except Exception as exc:  # a capability probe must never fail the call
            logger.warning(
                "ai.gateway: could not tell whether %s accepts effort=%s (%s); omitting effort",
                model,
                effort,
                exc,
            )
            return False
    return True


def _leg_max_output_tokens(provider: Any, model: str) -> int | None:
    """Known output-token cap reported by `provider` for `model`, or None."""
    per_model = getattr(provider, "max_output_tokens", None)
    if callable(per_model):
        try:
            limit = per_model(model)
        except Exception as exc:  # a capability probe must never fail the call
            logger.warning("ai.gateway: could not read max_output_tokens for %s (%s); skipping it", model, exc)
            return 0
        return int(limit) if limit is not None else None
    return None


def _sampling_audit(block: dict[str, Any]) -> dict[str, Any]:
    """`{"sampling": block}` for the audit call, or {} so an unsampled call's
    record and span arguments are exactly what they were."""
    return {"sampling": block} if block else {}


def _system_audit(request: ModelRequest) -> dict[str, Any]:
    """`{"system_sha256": digest}` when `system` is set, else `{}`.

    Hashes before handing kwargs to `_record_audit` so raw system instructions
    never enter audit records or GenAI telemetry spans.
    """
    return {"system_sha256": audit.prompt_fingerprint(request.system)} if request.system else {}


def _cache_token_audit(cache_read_tokens: int, cache_creation_tokens: int) -> dict[str, int]:
    """Non-zero provider prompt-cache token counts for audit/telemetry, else `{}`."""
    fields: dict[str, int] = {}
    if cache_read_tokens > 0:
        fields["cache_read_tokens"] = cache_read_tokens
    if cache_creation_tokens > 0:
        fields["cache_creation_tokens"] = cache_creation_tokens
    return fields


class GatewayClient:
    """Routes a request along its role's chain and records what happened."""

    def __init__(
        self,
        providers: dict[str, Provider] | None = None,
        *,
        cache: ResponseCache | None = None,
    ) -> None:
        self._providers = providers if providers is not None else {}
        # Optional by construction: a deployment that wants every call to reach
        # a live model passes no cache, and nothing about routing, budget or
        # audit changes. Caching is an economy, never a correctness dependency.
        # Falls back to the process-wide cache rather than requiring every
        # construction site to pass one. There are five in production, and a
        # per-site wiring step is a step somebody forgets — which is exactly how
        # install_shared_cache came to have zero callers.
        if cache is None:
            from ai.cache.store import shared_cache

            cache = shared_cache()
        self._cache = cache

    @property
    def cache(self) -> ResponseCache | None:
        return self._cache

    def _has_next(self, chain_legs: tuple[ChainLeg, ...], index: int) -> bool:
        """Whether any leg after `index` could be dispatched now."""
        return any(
            leg.provider in self._providers and not breakers.is_open(breaker_key(leg))
            for leg in chain_legs[index + 1 :]
        )

    def available_providers(self) -> frozenset[str]:
        """Vendors this deployment can actually reach.

        A chain leg whose vendor is absent is SKIPPED rather than counted as a
        failed attempt: a missing credential is a deployment fact, not a
        provider outage, and conflating them would make an unconfigured
        deployment look like a failing one.
        """
        return frozenset(self._providers)

    def call_sync(self, request: ModelRequest, *, operator: str) -> ModelResponse:
        """Issue `request`, falling through the chain as the rules allow."""
        if request.require_durable_audit and not audit.durable_sink_installed():
            raise audit.AuditPersistenceUnavailable("No durable AI call audit sink is installed.")
        # Input screening happens before anything is spent or sent. A guardrail
        # violation is an ANSWER, not a transport failure: it is raised, never
        # retried on a second vendor, because retrying it would defeat the
        # guardrail. `chain.should_fall_through` encodes the same rule.
        screen_input(request.prompt)

        # A hit is answered before the budget is consulted and before any leg
        # is tried. It costs nothing, so no ceiling may refuse it and
        # `budget.charge` is never reached for a call that was not made.
        # Screening still runs first: a prompt the guardrail rejects must be
        # rejected whether or not something like it was asked before.
        cache_model = self._cache_model(request.role)
        hit = self._cache_lookup(request, cache_model, operator=operator) if _cache_is_permitted() else None
        if hit is not None:
            self._audit_cache_hit(request, operator, cache_model)
            return hit

        allowed, reason = budget.check(operator, request.estimated_usd)
        if not allowed:
            # Audited before raising: a refused call is still a call someone
            # made, and the ceiling working is worth being able to show.
            self._record_audit(
                operator=operator,
                role=request.role,
                prompt=request.prompt,
                attempts=[{"provider": None, "reason": "budget_exceeded", "detail": reason}],
                served_by=None,
                model=None,
                latency_ms=0.0,
                cost_usd=0.0,
                tokens_in=0,
                tokens_out=0,
                require_durable=request.require_durable_audit,
                **_sampling_audit(sampling.report(request)),
                **_system_audit(request),
            )
            raise BudgetExceeded(reason)

        attempts: list[dict[str, Any]] = []
        started = time.perf_counter()
        # One deadline for the whole request, not one fresh timeout per
        # fallback leg.  With three configured providers the old code could
        # spend request.timeout_s three times before returning.
        deadline = started + max(0.001, float(request.timeout_s))

        chain_legs = resolve_chain(request.role)
        for index, leg in enumerate(chain_legs):
            provider = self._providers.get(leg.provider)
            if provider is None:
                attempts.append({"provider": leg.provider, "reason": "no_credentials", "skipped": True})
                continue
            # A vendor the breaker has taken out of rotation is skipped without
            # being dialled. Without this a comprehensively dead primary was
            # contacted on every single call and every call paid its timeout
            # before reaching a leg that works.
            if breakers.is_open(breaker_key(leg)):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "circuit_open"})
                continue
            # A leg that cannot see is SKIPPED, never handed a blind prompt.
            # Dropping the image and asking a text model "what is this?" gets a
            # confident answer about nothing at all, which is far worse than
            # falling through to a leg that can actually look. Mirrors how
            # `embed_sync` treats a vendor with no embeddings API.
            if request.images and not _leg_sees_images(provider, leg.model):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "provider_unavailable"})
                logger.info("ai.gateway: %s/%s cannot accept images; trying the next leg", leg.provider, leg.model)
                continue
            if request.system and not getattr(provider, "supports_system", False):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "provider_unavailable"})
                logger.info(
                    "ai.gateway: %s/%s cannot accept system prompts; trying the next leg", leg.provider, leg.model
                )
                continue
            if (
                request.thinking_mode is not None
                and getattr(provider, "supports_thinking", False)
                and not _leg_accepts_thinking(provider, leg.model, request.thinking_mode)
            ):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "provider_unavailable"})
                logger.info(
                    "ai.gateway: %s/%s does not support thinking_mode=%s; trying the next leg",
                    leg.provider,
                    leg.model,
                    request.thinking_mode,
                )
                continue
            if request.max_tokens is not None:
                model_max_out = _leg_max_output_tokens(provider, leg.model)
                if model_max_out is not None and request.max_tokens > model_max_out:
                    attempts.append({"provider": leg.provider, "model": leg.model, "reason": "provider_unavailable"})
                    logger.info(
                        "ai.gateway: %s/%s max output %d is below requested max_tokens=%d; trying the next leg",
                        leg.provider,
                        leg.model,
                        model_max_out,
                        request.max_tokens,
                    )
                    continue
            retention_ok, retention_reason = _leg_permits_retention(leg.provider, provider)
            if not retention_ok:
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": retention_reason})
                logger.info(
                    "ai.gateway: %s/%s excluded by the retention requirement (%s); trying the next leg",
                    leg.provider,
                    leg.model,
                    retention_reason,
                )
                continue
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "timeout"})
                break

            # Only fields this leg's adapter declares are sent; the keyword is
            # passed at all only when there is something to send, so a provider
            # written before sampling existed is called exactly as before.
            sampling_sent, sampling_unsupported = sampling.split_for_leg(
                sampling.requested(request), sampling.leg_support(provider)
            )
            prompt_cache_for_leg = (
                request.prompt_cache
                if request.prompt_cache is not None and getattr(provider, "supports_prompt_cache", False)
                else None
            )
            reservation = _hold_paid_attempt(operator, leg, request, cache_write_ttl=prompt_cache_for_leg)
            billed = reservation.estimated_usd if reservation is not None else 0.0
            provider_started = time.perf_counter()
            try:
                kwargs: dict[str, Any] = {
                    "model": leg.model,
                    "prompt": request.prompt,
                    "timeout_s": max(0.001, _leg_budget(request, remaining, self._has_next(chain_legs, index), leg)),
                }
                if request.images:
                    kwargs["images"] = request.images
                if sampling_sent:
                    kwargs["sampling"] = sampling_sent
                if request.system:
                    kwargs["system"] = request.system
                if prompt_cache_for_leg is not None:
                    kwargs["prompt_cache"] = prompt_cache_for_leg
                if getattr(provider, "supports_thinking", False):
                    thinking = request.thinking_payload()
                    if thinking is not None:
                        kwargs["thinking"] = thinking
                    if request.effort is not None:
                        if _leg_accepts_effort(provider, leg.model, request.effort):
                            kwargs["effort"] = request.effort
                        else:
                            logger.info(
                                "ai.gateway: %s/%s does not support effort=%s; omitting effort",
                                leg.provider,
                                leg.model,
                                request.effort,
                            )
                result = provider.complete(**kwargs)
                provider_call_ms = (time.perf_counter() - provider_started) * 1000
                billed = float(getattr(result, "cost_usd", 0.0) or 0.0)
            except ProviderError as exc:
                attempts.append(
                    {
                        "provider": leg.provider,
                        "model": leg.model,
                        "reason": exc.reason,
                        "elapsed_ms": (time.perf_counter() - provider_started) * 1000,
                    }
                )
                # Only a transport failure counts against the vendor. A refusal
                # or a 400 means it answered, and marking a working vendor down
                # for a malformed prompt would remove a leg the chain needs.
                breakers.record_outcome(breaker_key(leg), reason=exc.reason)
                if should_fall_through(exc.reason):
                    if time.perf_counter() >= deadline:
                        logger.info(
                            "ai.gateway: %s failed (%s) at the request deadline; no fallback time remains",
                            leg.provider,
                            exc.reason,
                        )
                        break
                    logger.info("ai.gateway: %s failed (%s); trying the next leg", leg.provider, exc.reason)
                    continue
                self._audit(request, operator, attempts, None, None, started, 0.0, 0, 0)
                raise
            except Exception as exc:  # an adapter bug must not look like a refusal
                attempts.append(
                    {
                        "provider": leg.provider,
                        "model": leg.model,
                        "reason": "adapter_error",
                        "elapsed_ms": (time.perf_counter() - provider_started) * 1000,
                    }
                )
                breakers.record_outcome(breaker_key(leg), reason="adapter_error")
                logger.exception("ai.gateway: adapter raised for %s: %s", leg.provider, exc)
                continue
            finally:
                if reservation is not None:
                    budget.settle(reservation, operator, billed)

            # Screen what came back before anything else happens to it.
            #
            # Placed here, after the leg served and before the answer is cached,
            # audited as served, or returned: a credential must not be stored in
            # the response cache, where a later identical prompt would be handed
            # it again without a provider ever being called.
            #
            # A rejection is an ANSWER, not a transport failure -- the same rule
            # the input guardrail follows. `should_fall_through` does not list
            # `guardrail_rejected`, so this correctly does not retry on a second
            # vendor: asking another model the same question is not a fix for
            # the first one having leaked, and would just spend money to leak
            # twice.
            scan_output(str(getattr(result, "text", "")))

            latency_ms = (time.perf_counter() - started) * 1000
            cost = float(getattr(result, "cost_usd", 0.0) or 0.0)
            tokens_in = int(getattr(result, "tokens_in", 0) or 0)
            tokens_out = int(getattr(result, "tokens_out", 0) or 0)
            cache_read_tokens = max(0, int(getattr(result, "cache_read_tokens", 0) or 0))
            cache_creation_tokens = max(0, int(getattr(result, "cache_creation_tokens", 0) or 0))
            attempts.append(
                {"provider": leg.provider, "model": leg.model, "reason": "served", "elapsed_ms": provider_call_ms}
            )
            breakers.record_outcome(breaker_key(leg), reason=None)
            if reservation is None:
                budget.charge(operator, cost)
            sampling_block = sampling.report(request, sampling_sent, sampling_unsupported)
            self._audit(
                request,
                operator,
                attempts,
                leg,
                leg.model,
                started,
                cost,
                tokens_in,
                tokens_out,
                timings={"execution_path": "buffered", "provider_call_ms": provider_call_ms},
                sampling_block=sampling_block,
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
            )
            served = ModelResponse(
                text=str(getattr(result, "text", "")),
                provider=leg.provider,
                model=leg.model,
                latency_ms=latency_ms,
                cost_usd=cost,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                attempts=tuple(attempts),
                downgraded_from=chain_legs[0].model if leg != chain_legs[0] else None,
                downgrade_reason=attempts[0]["reason"] if leg != chain_legs[0] else None,
                provider_call_ms=provider_call_ms,
                execution_path="buffered",
                sampling=sampling_block,
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
            )
            if _cache_is_permitted():
                self._cache_store(request, served, operator=operator)
            return served

        self._audit(request, operator, attempts, None, None, started, 0.0, 0, 0)
        tried = ", ".join(f"{a['provider']}={a['reason']}" for a in attempts) or "no legs"
        raise NoProviderAvailable(f"no model served role {request.role!r}: {tried}")

    def stream_sync(
        self,
        request: ModelRequest,
        *,
        operator: str,
        on_complete: Callable[[ModelResponse], None] | None = None,
    ) -> Iterator[str]:
        """Issue `request` and yield the answer as it arrives.

        A generator, not a coroutine. The AI job runner already gives this a
        dedicated worker thread and `ai/jobs/progress.py` already bridges that
        thread to the event loop, so streaming needs an iterator rather than an
        async rewrite of the path that budgets, screens and audits every model
        call. `ai/jobs/runner.py` states the same reasoning from the other side.

        **Every control on `call_sync` runs here too.** A second entry point is
        exactly how a control comes to run for half the traffic, so this shares
        the same helpers rather than reimplementing the sequence: `screen_input`,
        the cache, `budget.check`, the breaker and image-capability skips,
        `StreamScanner` (the streaming form of `scan_output`),
        `breakers.record_outcome`, `budget.charge`, `_audit`, `_cache_store`.

        Three rules exist only here:

        * **A vendor that cannot stream degrades to `complete()`** rather than
          being skipped. Losing a leg because it lacks a nicety would make the
          chain shorter for streamed calls than for buffered ones.
        * **A failure after the first token does not fall through.** The
          operator has already read part of one vendor's answer; continuing it
          with another splices two opinions into one.
        * **Cancellation still charges and still audits.** The tokens were
          generated whether or not anyone read them, so `finally` — not the
          success path — owns both. A cancel that costs nothing is a way to
          spend money the ceiling cannot see.

        `on_complete` receives the finished `ModelResponse` — which vendor
        served, what it cost, how long it took. A generator can only yield text,
        and the caller needs the rest to report the job's result; a callback is
        explicit about that where reaching into the client afterwards would be
        guesswork that silently returns nothing when it is wrong.
        """
        if (
            request.require_durable_audit
            or sampling.is_sampled(request)
            or request.thinking_mode is not None
            or request.effort is not None
        ):
            # Never release partial model output before its durable audit is
            # acknowledged. The strict path buffers through call_sync; legacy
            # streaming remains unchanged when the flag is false.
            #
            # Sampled, thinking, and effort requests are buffered too: the
            # stream bodies carry no sampling/thinking fields, and a second
            # place to map them is a second place for them to be dropped. One
            # piece of text, every control intact.
            response = self.call_sync(request, operator=operator)
            if on_complete is not None:
                on_complete(response)
            yield response.text
            return
        screen_input(request.prompt)

        cache_model = self._cache_model(request.role)
        hit = self._cache_lookup(request, cache_model, operator=operator) if _cache_is_permitted() else None
        if hit is not None:
            self._audit_cache_hit(request, operator, cache_model)
            # One piece. A cached answer has no arrival to follow, and pretending
            # otherwise by re-chunking it would be theatre.
            if on_complete is not None:
                on_complete(hit)
            yield hit.text
            return

        allowed, reason = budget.check(operator, request.estimated_usd)
        if not allowed:
            self._record_audit(
                operator=operator,
                role=request.role,
                prompt=request.prompt,
                attempts=[{"provider": None, "reason": "budget_exceeded", "detail": reason}],
                served_by=None,
                model=None,
                latency_ms=0.0,
                cost_usd=0.0,
                tokens_in=0,
                tokens_out=0,
                require_durable=request.require_durable_audit,
                **_sampling_audit(sampling.report(request)),
                **_system_audit(request),
            )
            raise BudgetExceeded(reason)

        attempts: list[dict[str, Any]] = []
        started = time.perf_counter()
        deadline = started + max(0.001, float(request.timeout_s))

        chain_legs = resolve_chain(request.role)
        for index, leg in enumerate(chain_legs):
            provider = self._providers.get(leg.provider)
            if provider is None:
                attempts.append({"provider": leg.provider, "reason": "no_credentials", "skipped": True})
                continue
            if breakers.is_open(breaker_key(leg)):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "circuit_open"})
                continue
            if request.images and not _leg_sees_images(provider, leg.model):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "provider_unavailable"})
                logger.info("ai.gateway: %s/%s cannot accept images; trying the next leg", leg.provider, leg.model)
                continue
            if request.system and not getattr(provider, "supports_system", False):
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "provider_unavailable"})
                logger.info(
                    "ai.gateway: %s/%s cannot accept system prompts; trying the next leg", leg.provider, leg.model
                )
                continue
            retention_ok, retention_reason = _leg_permits_retention(leg.provider, provider)
            if not retention_ok:
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": retention_reason})
                logger.info(
                    "ai.gateway: %s/%s excluded by the retention requirement (%s); trying the next leg",
                    leg.provider,
                    leg.model,
                    retention_reason,
                )
                continue

            if time.perf_counter() >= deadline:
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": "timeout"})
                break

            prompt_cache_for_leg = (
                request.prompt_cache
                if request.prompt_cache is not None and getattr(provider, "supports_prompt_cache", False)
                else None
            )
            reservation = _hold_paid_attempt(operator, leg, request, cache_write_ttl=prompt_cache_for_leg)

            served, fell_through = yield from self._stream_one_leg(
                request,
                operator,
                provider,
                leg,
                attempts,
                started,
                on_complete,
                reservation,
                chain_legs[0] if chain_legs else None,
                deadline,
                self._has_next(chain_legs, index),
            )
            if served:
                return
            if not fell_through:
                # The leg failed in a way that must not be retried elsewhere —
                # it had already spoken, or it refused. `_stream_one_leg` has
                # raised in those cases, so reaching here means a hard stop.
                return

        self._audit(request, operator, attempts, None, None, started, 0.0, 0, 0)
        tried = ", ".join(f"{a['provider']}={a['reason']}" for a in attempts) or "no legs"
        raise NoProviderAvailable(f"no model served role {request.role!r}: {tried}")

    def _stream_one_leg(
        self,
        request: ModelRequest,
        operator: str,
        provider: Any,
        leg: ChainLeg,
        attempts: list[dict[str, Any]],
        started: float,
        on_complete: Callable[[ModelResponse], None] | None = None,
        reservation: budget.Reservation | None = None,
        primary_leg: ChainLeg | None = None,
        deadline: float | None = None,
        has_next: bool = False,
    ) -> Any:
        """Run one leg. Yields text; returns (served, may_fall_through).

        Split out so `stream_sync` reads as the control sequence it is, and so
        the `finally` that charges and audits a cancelled stream has a single
        home rather than being repeated per exit.
        """
        scanner = StreamScanner()
        tokens_in = tokens_out = cache_read_tokens = cache_creation_tokens = 0
        prompt_cache_for_leg = (
            request.prompt_cache
            if request.prompt_cache is not None and getattr(provider, "supports_prompt_cache", False)
            else None
        )
        cache_write_ttl = prompt_cache_for_leg or "5m"
        spoke = False
        completed = False
        charged = False
        # The buffered path's adapter already priced the call; the streaming
        # path has only token counts, so the cost is computed from the same
        # table rather than a second one.
        known_cost: float | None = None
        final_text = ""
        provider_started: float | None = None
        first_chunk_at: float | None = None
        settled_timings: dict[str, Any] | None = None

        def _timing_payload() -> dict[str, Any]:
            now = time.perf_counter()
            provider_ms = None if provider_started is None else (now - provider_started) * 1000
            first_chunk_ms = (
                None
                if provider_started is None or first_chunk_at is None
                else (first_chunk_at - provider_started) * 1000
            )
            generation_ms = None if first_chunk_at is None else max(0.0, (now - first_chunk_at) * 1000)
            rate = None
            if generation_ms is not None and generation_ms > 0 and tokens_out > 0:
                rate = tokens_out * 1000 / generation_ms
            return {
                "execution_path": "streaming"
                if getattr(provider, "supports_streaming", False)
                else "buffered_fallback",
                "provider_call_ms": provider_ms,
                "time_to_first_chunk_ms": first_chunk_ms,
                "generation_after_first_chunk_ms": generation_ms,
                "output_tokens_per_second": rate,
            }

        def _attempt_payload(reason: str) -> dict[str, Any]:
            item: dict[str, Any] = {"provider": leg.provider, "model": leg.model, "reason": reason}
            if provider_started is not None:
                item["elapsed_ms"] = (time.perf_counter() - provider_started) * 1000
            return item

        def _settle(reason: str) -> None:
            """Record what happened, once, whatever the exit was.

            Called from `finally`, so a stream abandoned by its consumer — a
            closed panel, a cancelled job — is charged and audited exactly like
            one that ran to the end. `GeneratorExit` does not reach the success
            path, which is why this cannot live there.

            **An abandoned stream usually has no reported usage.** Every wire
            format here sends token counts in a final frame, so a stream cut off
            part-way reports zero — while the vendor generated and billed for
            real tokens. Charging that zero would make cancellation a way to
            spend money the ceiling cannot see, so an unmeasured partial is
            charged at the request's own estimate instead. That follows the rule
            `estimate_cost` already states for an unpriced model: under-counting
            spend is the failure mode that matters, over-counting only refuses a
            later call early.

            **This is per LEG, where `call_sync` audits per request.** That is
            deliberate rather than incidental: a leg only reaches here if it
            produced billable tokens, so a leg that failed before saying
            anything still adds no record. A leg that streamed half an answer
            and then died did real, billed work, and a request that falls
            through after that has genuinely paid two vendors — one record each
            is what makes that legible.
            """
            nonlocal charged, settled_timings
            if charged:
                return
            charged = True
            cost = (
                known_cost
                if known_cost is not None
                else self._stream_cost(
                    leg,
                    tokens_in,
                    tokens_out,
                    cache_read_tokens=cache_read_tokens,
                    cache_creation_tokens=cache_creation_tokens,
                    cache_write_ttl=cache_write_ttl,
                )
            )
            if cost <= 0.0 and reason == "partial":
                cost = float(request.estimated_usd or 0.0)
            settled_timings = _timing_payload()
            attempt = {"provider": leg.provider, "model": leg.model, "reason": reason}
            already_timed = bool(
                attempts
                and attempts[-1].get("provider") == leg.provider
                and attempts[-1].get("model") == leg.model
                and "elapsed_ms" in attempts[-1]
            )
            if settled_timings["provider_call_ms"] is not None and not already_timed:
                attempt["elapsed_ms"] = settled_timings["provider_call_ms"]
            attempts.append(attempt)
            budget.settle(reservation, operator, cost)
            self._audit(
                request,
                operator,
                attempts,
                leg,
                leg.model,
                started,
                cost,
                tokens_in,
                tokens_out,
                timings=settled_timings,
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
            )

        try:
            # The adapter timeout gets only the time left in the request-wide
            # budget.  A provider that failed first cannot grant the fallback a
            # fresh full timeout.
            remaining = (
                max(0.0, deadline - time.perf_counter()) if deadline is not None else max(0.0, float(request.timeout_s))
            )
            if remaining <= 0:
                raise ProviderError("timeout", provider=leg.provider, model=leg.model)
            # While a later leg can still answer, this one gets only its cap.
            # The adapter applies it as its read timeout, so it bounds the wait
            # for the first token; after that the no-splice rule below holds.
            remaining = _leg_budget(request, remaining, has_next, leg)

            if getattr(provider, "supports_streaming", False):
                kwargs: dict[str, Any] = {
                    "model": leg.model,
                    "prompt": request.prompt,
                    "timeout_s": max(0.001, remaining),
                }
                if request.images:
                    kwargs["images"] = request.images
                if request.system:
                    kwargs["system"] = request.system
                if prompt_cache_for_leg is not None:
                    kwargs["prompt_cache"] = prompt_cache_for_leg
                provider_started = time.perf_counter()
                for chunk in provider.stream(**kwargs):
                    if deadline is not None and time.perf_counter() >= deadline:
                        raise ProviderError("timeout", provider=leg.provider, model=leg.model)
                    tokens_in += int(getattr(chunk, "tokens_in", 0) or 0)
                    tokens_out += int(getattr(chunk, "tokens_out", 0) or 0)
                    cache_read_tokens += max(0, int(getattr(chunk, "cache_read_tokens", 0) or 0))
                    cache_creation_tokens += max(0, int(getattr(chunk, "cache_creation_tokens", 0) or 0))
                    text = str(getattr(chunk, "text", "") or "")
                    if not text:
                        continue
                    # Raises GuardrailViolation, which is an ANSWER: it
                    # propagates rather than falling through to another vendor.
                    released = scanner.feed(text)
                    if released:
                        if first_chunk_at is None:
                            first_chunk_at = time.perf_counter()
                        spoke = True
                        yield released
                tail = scanner.finish()
                if tail:
                    if first_chunk_at is None:
                        first_chunk_at = time.perf_counter()
                    spoke = True
                    yield tail
                final_text = scanner.text
            else:
                # Degrade, do not skip. The whole answer in one piece is still
                # an answer, and it keeps the chain the same length for both.
                buffered: dict[str, Any] = {
                    "model": leg.model,
                    "prompt": request.prompt,
                    "timeout_s": max(0.001, remaining),
                }
                # The images travel on the degraded path too. Dropping them here
                # asked a vision model about a picture it was never sent.
                if request.images:
                    buffered["images"] = request.images
                if request.system:
                    buffered["system"] = request.system
                if prompt_cache_for_leg is not None:
                    buffered["prompt_cache"] = prompt_cache_for_leg
                provider_started = time.perf_counter()
                result = provider.complete(**buffered)
                text = str(getattr(result, "text", ""))
                scan_output(text)
                tokens_in = int(getattr(result, "tokens_in", 0) or 0)
                tokens_out = int(getattr(result, "tokens_out", 0) or 0)
                cache_read_tokens = max(0, int(getattr(result, "cache_read_tokens", 0) or 0))
                cache_creation_tokens = max(0, int(getattr(result, "cache_creation_tokens", 0) or 0))
                known_cost = float(getattr(result, "cost_usd", 0.0) or 0.0)
                final_text = text
                spoke = bool(text)
                yield text
            completed = True
        except ProviderError as exc:
            breakers.record_outcome(breaker_key(leg), reason=exc.reason)
            if spoke:
                # Already partway through this vendor's answer. Continuing it
                # with a different model would splice two opinions and present
                # them as one, which is worse than an error.
                attempts.append(_attempt_payload(exc.reason))
                logger.warning(
                    "ai.gateway: %s failed %d characters into a stream; not falling through",
                    leg.provider,
                    len(scanner.text),
                )
                raise
            attempts.append(_attempt_payload(exc.reason))
            if should_fall_through(exc.reason):
                logger.info("ai.gateway: %s failed (%s); trying the next leg", leg.provider, exc.reason)
                return False, True
            raise
        except GuardrailViolation:
            # Never retried on a second vendor: asking another model the same
            # question is not a fix for the first one having leaked.
            attempts.append(_attempt_payload("guardrail_rejected"))
            raise
        except Exception as exc:  # an adapter bug must not look like a refusal
            breakers.record_outcome(breaker_key(leg), reason="adapter_error")
            attempts.append(_attempt_payload("adapter_error"))
            logger.exception("ai.gateway: adapter raised while streaming from %s: %s", leg.provider, exc)
            if spoke:
                raise
            return False, True
        finally:
            if completed:
                breakers.record_outcome(breaker_key(leg), reason=None)
                _settle("served")
            elif spoke or tokens_out:
                # Abandoned, or failed after generating tokens. Either way the
                # vendor did work somebody has to pay for and compliance has to
                # be able to see.
                _settle("partial")
            elif reservation is not None and not charged:
                # The transport may have billed before raising without sending
                # usage. Settle the held estimate before trying another vendor.
                budget.settle(reservation, operator, reservation.estimated_usd)

        if completed:
            # Only a whole answer is cached. A partial one would be served
            # complete to the next identical prompt.
            timing = settled_timings or _timing_payload()
            response = ModelResponse(
                text=final_text,
                provider=leg.provider,
                model=leg.model,
                latency_ms=(time.perf_counter() - started) * 1000,
                cost_usd=(
                    known_cost
                    if known_cost is not None
                    else self._stream_cost(
                        leg,
                        tokens_in,
                        tokens_out,
                        cache_read_tokens=cache_read_tokens,
                        cache_creation_tokens=cache_creation_tokens,
                        cache_write_ttl=cache_write_ttl,
                    )
                ),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                attempts=tuple(attempts),
                downgraded_from=primary_leg.model if primary_leg is not None and leg != primary_leg else None,
                downgrade_reason=attempts[0]["reason"] if primary_leg is not None and leg != primary_leg else None,
                provider_call_ms=timing["provider_call_ms"],
                time_to_first_chunk_ms=timing["time_to_first_chunk_ms"],
                generation_after_first_chunk_ms=timing["generation_after_first_chunk_ms"],
                output_tokens_per_second=timing["output_tokens_per_second"],
                execution_path=timing["execution_path"],
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
            )
            if _cache_is_permitted():
                self._cache_store(request, response, operator=operator)
            if on_complete is not None:
                on_complete(response)
        return completed, False

    def embed_sync(self, texts: list[str], *, operator: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> Any:
        """Embed `texts` along the `embedding` chain, under the same controls.

        Embeddings were the one model call with no ceiling and no record:
        `api/brain.py` picked a backend inline, fell back to OpenAI or Ollama
        with a hand-written `if`, and left no trace of what it cost. They are a
        model call, so they go through the same door.

        A vendor with no embeddings API raises `provider_unavailable`, which
        falls through -- the chain reaches one that can embed instead of failing
        the request, which is what that inline `if` was approximating.

        An embedding is a prompt: the texts leave the machine and the vector is
        the vendor's record of them. So the retention requirement applies here
        too, with the same rule and the same attempt reason -- a deployment that
        asked for zero retention and had its text embedded by a standard vendor
        has been breached through the one call nobody counted as a conversation.
        """
        if not texts:
            raise ValueError("embedding needs at least one text")

        # Screened for the same reason a completion is: these texts are stored,
        # and an injected instruction in a stored vector is a delayed prompt.
        for text in texts:
            screen_input(text)

        allowed, reason = budget.check(operator, 0.0)
        if not allowed:
            raise BudgetExceeded(reason)

        attempts: list[dict[str, Any]] = []
        started = time.perf_counter()
        fingerprint = "\n".join(texts)

        for leg in resolve_chain("embedding"):
            provider = self._providers.get(leg.provider)
            if provider is None:
                attempts.append({"provider": leg.provider, "reason": "no_credentials", "skipped": True})
                continue
            embed = getattr(provider, "embed", None)
            if embed is None:
                attempts.append({"provider": leg.provider, "reason": "provider_unavailable"})
                continue
            retention_ok, retention_reason = _leg_permits_retention(leg.provider, provider)
            if not retention_ok:
                attempts.append({"provider": leg.provider, "model": leg.model, "reason": retention_reason})
                logger.info(
                    "ai.gateway: %s/%s excluded from embedding by the retention requirement (%s)",
                    leg.provider,
                    leg.model,
                    retention_reason,
                )
                continue
            reservation = _hold_paid_attempt(operator, leg, texts=texts)
            billed = reservation.estimated_usd if reservation is not None else 0.0
            provider_started = time.perf_counter()
            try:
                result = embed(model=leg.model, texts=texts, timeout_s=timeout_s)
                provider_call_ms = (time.perf_counter() - provider_started) * 1000
                billed = float(getattr(result, "cost_usd", 0.0) or 0.0)
            except ProviderError as exc:
                attempts.append(
                    {
                        "provider": leg.provider,
                        "model": leg.model,
                        "reason": exc.reason,
                        "elapsed_ms": (time.perf_counter() - provider_started) * 1000,
                    }
                )
                if should_fall_through(exc.reason):
                    continue
                self._audit_embedding(fingerprint, operator, attempts, None, None, started, 0.0, 0)
                raise
            except Exception as exc:
                attempts.append(
                    {
                        "provider": leg.provider,
                        "model": leg.model,
                        "reason": "adapter_error",
                        "elapsed_ms": (time.perf_counter() - provider_started) * 1000,
                    }
                )
                logger.exception("ai.gateway: embedding adapter raised for %s: %s", leg.provider, exc)
                continue
            finally:
                if reservation is not None:
                    budget.settle(reservation, operator, billed)

            cost = float(getattr(result, "cost_usd", 0.0) or 0.0)
            tokens_in = int(getattr(result, "tokens_in", 0) or 0)
            attempts.append(
                {"provider": leg.provider, "model": leg.model, "reason": "served", "elapsed_ms": provider_call_ms}
            )
            if reservation is None:
                budget.charge(operator, cost)
            self._audit_embedding(
                fingerprint,
                operator,
                attempts,
                leg,
                leg.model,
                started,
                cost,
                tokens_in,
                timings={"execution_path": "embedding", "provider_call_ms": provider_call_ms},
            )
            return result

        self._audit_embedding(fingerprint, operator, attempts, None, None, started, 0.0, 0)
        tried = ", ".join(f"{a['provider']}={a['reason']}" for a in attempts) or "no legs"
        raise NoProviderAvailable(f"no model served role 'embedding': {tried}")

    def _audit_embedding(
        self,
        fingerprint: str,
        operator: str,
        attempts: list[dict[str, Any]],
        leg: ChainLeg | None,
        model: str | None,
        started: float,
        cost: float,
        tokens_in: int,
        timings: dict[str, Any] | None = None,
    ) -> None:
        self._record_audit(
            operator=operator,
            role="embedding",
            prompt=fingerprint,
            attempts=attempts,
            served_by=leg.provider if leg else None,
            model=model,
            latency_ms=(time.perf_counter() - started) * 1000,
            cost_usd=cost,
            tokens_in=tokens_in,
            tokens_out=0,
            timings=timings,
        )

    def call_structured(
        self,
        request: ModelRequest,
        *,
        operator: str,
        required: dict[str, tuple[type, ...]] | None = None,
        ranges: dict[str, tuple[float, float]] | None = None,
    ) -> dict[str, Any]:
        """Issue `request` and validate the response before any caller sees it.

        Validation is not coercion: a response the model did not produce in the
        requested shape raises GuardrailViolation, and the caller's fallback to
        a deterministic answer is the safe result. The gateway does NOT retry a
        validation failure on the next leg -- the model answered, it just did
        not answer in the contract.
        """
        response = self.call_sync(request, operator=operator)
        return validate_output(response.text, required=required, ranges=ranges)

    # -- cache -----------------------------------------------------------------

    @staticmethod
    def _stream_cost(
        leg: ChainLeg,
        tokens_in: int,
        tokens_out: int,
        *,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
        cache_write_ttl: str = "5m",
    ) -> float:
        """Price a streamed call from the same table the adapters use.

        A stream reports usage and not a price, so the cost has to be computed
        here. Imported lazily because `ai.gateway.adapters` imports this module
        — and deliberately reused rather than reimplemented: a second pricing
        table is a second place for a streamed call to be charged differently
        from a buffered one.
        """
        from ai.gateway.adapters import estimate_cost

        if cache_read_tokens or cache_creation_tokens:
            return estimate_cost(
                leg.model,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                provider=leg.provider,
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
                cache_write_ttl=cache_write_ttl,
            )
        return estimate_cost(leg.model, tokens_in=tokens_in, tokens_out=tokens_out, provider=leg.provider)

    def _cache_model(self, role: str) -> str:
        """The model a lookup is keyed on: the first leg this deployment can reach.

        Not simply the chain head -- a leg whose vendor has no credentials is
        skipped at dispatch, so keying on it would key every entry on a model
        that never answers. When a reachable leg fails at runtime and a later
        leg serves, the answer is stored under the model that actually served,
        so the next lookup misses. That is a lost economy, never a wrong answer:
        an answer is only ever served under the identity that produced it.
        """
        for leg in resolve_chain(role):
            if leg.provider in self._providers:
                return leg.model
        return ""

    @staticmethod
    def _cache_state(request: ModelRequest) -> str:
        """The state an answer is bound to: declared tool state PLUS the images.

        The cache's own rule is that a request declaring no `tool_state` is not
        cached at all -- silence means do not cache. That rule is preserved
        exactly: an image request that declares no tool state still returns ""
        here and is still not cached. What this adds is that when a request IS
        cacheable, two different images can never share a key.
        """
        if not request.tool_state:
            # Still uncacheable, by the module's existing policy. Returning a
            # fingerprint alone here would quietly start caching image or
            # sampled calls that never opted in.
            return ""
        state = request.tool_state
        fingerprint = request.image_fingerprint()
        if fingerprint:
            state = f"{state}|img:{fingerprint}"
        # Sampling joins the key: a temperature-0 answer must never be served
        # for a temperature-0.8 request, nor sample 0's answer for sample 3.
        sampled = sampling.fingerprint(request)
        if sampled:
            state = f"{state}|samp:{sampled}"
        if request.system:
            sys_digest = hashlib.sha256(request.system.encode()).hexdigest()
            state = f"{state}|sys:{sys_digest}"
        if request.thinking_mode is not None or request.effort is not None:
            think_spec = f"{request.thinking_mode or ''}:{request.thinking_budget_tokens or ''}:{request.effort or ''}"
            think_digest = hashlib.sha256(think_spec.encode()).hexdigest()
            state = f"{state}|think:{think_digest}"
        return state

    def _cache_lookup(self, request: ModelRequest, cache_model: str, *, operator: str = "") -> ModelResponse | None:
        if self._cache is None or not cache_model:
            return None
        try:
            lookup = self._cache.get_with_age(
                prompt=request.prompt,
                model=cache_model,
                tool_state=self._cache_state(request),
                max_age_s=request.max_cache_age_s,
                scope=operator,
            )
        except Exception:  # a cache fault must never fail a call
            logger.exception("ai.gateway: cache lookup failed; treating as a miss")
            return None
        if lookup is None or not isinstance(lookup.value, ModelResponse):
            return None
        hit = lookup.value
        # Reported as free and as cached. A cached answer that still reported
        # its original cost would double-count spend in every operator report.
        return replace(
            hit,
            cost_usd=0.0,
            cached=True,
            cache_age_s=lookup.age_s,
            provider_call_ms=None,
            time_to_first_chunk_ms=None,
            generation_after_first_chunk_ms=None,
            output_tokens_per_second=None,
            execution_path="cache",
            attempts=({"provider": hit.provider, "model": hit.model, "reason": "cache_hit"},),
        )

    def _cache_store(self, request: ModelRequest, response: ModelResponse, *, operator: str = "") -> None:
        """Store a served answer. Only a served answer ever gets here."""
        if self._cache is None or not response.text:
            return
        try:
            self._cache.put(
                prompt=request.prompt,
                model=response.model,
                tool_state=self._cache_state(request),
                scope=operator,
                value=response,
            )
        except Exception:  # a cache fault must never fail a call
            logger.exception("ai.gateway: cache store failed; the answer still stands")

    def _audit_cache_hit(self, request: ModelRequest, operator: str, model: str) -> None:
        """A hit is still a call somebody made, and it is recorded as one."""
        self._record_audit(
            operator=operator,
            role=request.role,
            prompt=request.prompt,
            attempts=[{"provider": "cache", "model": model, "reason": "cache_hit"}],
            served_by="cache",
            model=model,
            latency_ms=0.0,
            cost_usd=0.0,
            tokens_in=0,
            tokens_out=0,
            timings={"execution_path": "cache"},
            require_durable=request.require_durable_audit,
            **_sampling_audit(sampling.report(request)),
            **_system_audit(request),
        )

    def _audit(
        self,
        request: ModelRequest,
        operator: str,
        attempts: list[dict[str, Any]],
        leg: ChainLeg | None,
        model: str | None,
        started: float,
        cost: float,
        tokens_in: int,
        tokens_out: int,
        timings: dict[str, Any] | None = None,
        sampling_block: dict[str, Any] | None = None,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
    ) -> None:
        _note_attempts(attempts)
        self._record_audit(
            operator=operator,
            role=request.role,
            prompt=request.prompt,
            attempts=attempts,
            served_by=leg.provider if leg else None,
            model=model,
            latency_ms=(time.perf_counter() - started) * 1000,
            cost_usd=cost,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            timings=timings,
            require_durable=request.require_durable_audit,
            **_sampling_audit(sampling_block if sampling_block is not None else sampling.report(request)),
            **_system_audit(request),
            **_cache_token_audit(cache_read_tokens, cache_creation_tokens),
        )

    @staticmethod
    def _record_audit(*, require_durable: bool = False, **kwargs: Any) -> dict[str, Any]:
        """Emit an explicitly classified audit record.

        Ordinary model and embedding calls use explicit low-impact best effort.
        Risk-sensitive callers opt into the acknowledgement-required path; no
        gateway call silently inherits the legacy unclassified mode.

        Every call also emits one OpenTelemetry GenAI span (no content; best
        effort, never raises) -- `ai/gateway/genai_semconv.py`.
        """
        from ai.gateway.genai_semconv import emit_call_span

        emit_call_span(kwargs)
        if require_durable:
            return audit.record_high_impact_call(**kwargs)
        return audit.record_low_impact_call(**kwargs)


__all__ = [
    "DEFAULT_TIMEOUT_S",
    "BudgetExceeded",
    "GatewayClient",
    "MAX_IMAGE_BYTES",
    "SUPPORTED_IMAGE_TYPES",
    "GatewayError",
    "ImageRef",
    "ModelRequest",
    "ModelResponse",
    "NoProviderAvailable",
    "Provider",
    "ProviderError",
    "breaker_key",
    "leg_outcomes",
    "reset_leg_outcomes",
]
