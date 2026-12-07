# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The model chain: which model answers, and which one answers when it cannot.

**Model identifiers are data, never code.** Every chain below is a *default*
written into config and editable by a superadmin at runtime. This is not a style
preference: the committed defaults still named `gpt-4o` and
`claude-3-5-sonnet-20241022` -- two 2024 models -- in September 2026, because
anything hard-coded in a module goes stale silently and needs a redeploy to fix.

Before this module the settings existed and did nothing. `llm_provider`,
`llm_model`, `llm_fallback_provider` and `llm_fallback_model` were declared in
the settings form, carried in PlatformConfigBody, defaulted in
api/superadmin/platform.py, round-tripped through the config store -- and read
by no runtime code at all. Backend selection happened in
`api/brain.py::_detect_llm_backend` from environment variables, which never
consults the store. A superadmin could set the primary and fallback model, save,
and change nothing.

The fallback did not exist as behaviour either: one provider failure became a
502 without a second leg being tried.

See docs/audit/plans/2026-09-05-ai-core.md Part 1A for the reasoning behind the
default ordering, including why the reasoning chain's second leg is a different
vendor rather than a cheaper model from the same one.
"""

from __future__ import annotations

import logging
import json
import os
import ipaddress
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChainLeg:
    """One model in a role's ordered chain."""

    provider: str
    model: str

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.model.strip():
            raise ValueError("a chain leg needs both a provider and a model")


#: Ordered fallback chains per role. First entry is the primary.
#:
#: `reasoning`'s second leg is deliberately a different vendor. The tempting
#: choice is a cheaper model from the primary's own family -- same API, one-line
#: change -- but it shares that vendor's control plane, authentication and
#: status page, so in the incident a fallback exists for both legs fail together
#: and the fallback is decorative. Vendor diversity is what makes it real.
DEFAULT_CHAINS: Final[dict[str, tuple[ChainLeg, ...]]] = {
    "reasoning": (
        ChainLeg("anthropic", "claude-opus-5"),
        ChainLeg("openai", "gpt-5.5"),
        ChainLeg("google", "gemini-3.1-pro"),
    ),
    "fast": (
        ChainLeg("anthropic", "claude-sonnet-5"),
        ChainLeg("anthropic", "claude-haiku-4-5-20251001"),
        ChainLeg("google", "gemini-3.5-flash"),
    ),
    "vision": (
        ChainLeg("google", "gemini-3.5-flash"),
        ChainLeg("anthropic", "claude-opus-5"),
    ),
    "embedding": (
        ChainLeg("openai", "text-embedding-3-large"),
        ChainLeg("google", "gemini-embedding"),
    ),
}

#: Local inference joins a chain four ways, in descending order of deliberateness:
#: `llm_local_only` (the exclusive privacy mode, for a deployment that must not
#: egress prompts), `llm_local_first` (leads, hosted legs behind it),
#: `llm_local_enabled` (appended last), and automatically at the head when no leg
#: in the chain is credentialed — because a platform with no API key had no AI at
#: all, which is worse than a weaker answer. Capability drops sharply in every
#: case; the UI has to say so.
LOCAL_PROVIDER: Final = "ollama"

#: Reasons that mean "this leg could not answer" -- try the next one.
_TRANSPORT_FAILURES: Final[frozenset[str]] = frozenset(
    {
        "connection_error",
        "timeout",
        "rate_limited",
        "server_error",
        "overloaded",
        "provider_unavailable",
        # An adapter bug, not a vendor's answer. Listed explicitly rather than
        # left unknown because `GatewayClient` already advances to the next leg
        # when an adapter raises an unexpected exception -- without this row the
        # same bug halted the chain when it arrived as a ProviderError and
        # continued it when it arrived raw, which is two behaviours for one
        # fault.
        "adapter_error",
    }
)

#: Reasons that ARE an answer. Retrying these on another vendor does not get a
#: better result, it launders a failure into a different one -- and for a
#: guardrail rejection it actively defeats the guardrail.
_ANSWERS: Final[frozenset[str]] = frozenset(
    {
        "guardrail_rejected",
        "refusal",
        "budget_exceeded",
        "bad_request",
        "invalid_request",
        "content_filtered",
    }
)


def should_fall_through(reason: str) -> bool:
    """True when `reason` means the next leg should be tried.

    Unknown reasons do NOT fall through. A reason this module has not been
    taught is not evidence that retrying is safe, and silently retrying an
    unrecognised refusal on a second vendor is the failure mode this predicate
    exists to prevent.
    """
    normalised = (reason or "").strip().lower()
    if normalised in _ANSWERS:
        return False
    if normalised in _TRANSPORT_FAILURES:
        return True
    logger.warning("should_fall_through: unrecognised reason %r; refusing to fall through", reason)
    return False


def _read_saved_policy() -> tuple[dict | None, str]:
    """(saved policy, "") when a valid one is stored, else (None, why not).

    Split out of `_stored_config` so the SAME read can be reported, not just
    obeyed: `egress_policy_state` tells an operator why hosted models are not
    being used, from the code path that decided it.
    """
    try:
        from api.superadmin import platform

        store = platform._get_config_store()
        if store is None:
            return None, "config store unavailable"
        raw, available = store.read_with_status(platform._PLATFORM_CONFIG_KEY)
        if not available:
            return None, "config read unavailable"
        if raw is None:
            return None, "no saved egress policy"
        saved = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(saved, dict) or type(saved.get("llm_local_only")) is not bool:
            return None, "saved egress policy missing or invalid"
        return {**platform._PLATFORM_CONFIG_DEFAULTS, **saved}, ""
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _stored_config() -> dict:
    """Read the durable egress policy, distinguishing absence from an outage.

    A missing row can mean fresh install, deletion, or a restored DB. None
    proves hosted egress was allowed. Only a valid, explicit saved boolean
    policy permits the configured chain; all other states admit local only.
    This is evaluated on every resolution.
    """
    saved, problem = _read_saved_policy()
    if saved is not None:
        return saved
    logger.warning("model chain: egress policy unavailable (%s); restricting to local inference", problem)
    return {"llm_local_only": True}


def egress_policy_state() -> dict[str, object]:
    """Why the chain is, or is not, allowed to reach hosted vendors — for display.

    The fail-closed policy above is correct and stays; what was missing is any
    way for an operator to SEE it. Measured 2026-10-01: a deployment with an
    API key set and no saved policy resolved every role to the local leg only,
    and every AI page reported "no backend configured" — while a key sat in the
    environment. The fix for that is a superadmin saving the policy, not a
    weaker gate, so this names the fix instead of hiding the cause.
    """
    saved, problem = _read_saved_policy()
    if saved is None:
        return {
            "state": "local_only_unsaved",
            "hosted_allowed": False,
            "detail": (
                f"Hosted AI vendors are blocked: {problem}. Only a local model may answer until a "
                "superadmin saves the platform configuration with 'local only' switched off."
            ),
            "local_endpoint_approved": _sovereign_local_endpoint(),
        }
    if _truthy(saved.get("llm_local_only")):
        return {
            "state": "local_only_saved",
            "hosted_allowed": False,
            "detail": "Local-only mode is on: prompts never leave this deployment.",
            "local_endpoint_approved": _sovereign_local_endpoint(),
        }
    return {
        "state": "hosted_allowed",
        "hosted_allowed": True,
        "detail": "Hosted AI vendors are permitted by the saved platform configuration.",
        "local_endpoint_approved": _sovereign_local_endpoint(),
    }


DEFAULT_LOCAL_MODEL: Final = "llama3"


def _configured_legs(config: dict, role: str) -> list[ChainLeg] | None:
    """The ordered chain a superadmin saved for `role`, or None.

    Returns None -- not an empty list -- for anything malformed, so the caller
    degrades to the committed default rather than to no model at all. An editor
    that can produce a chain with no legs is an editor that can take the AI
    offline through a typo.
    """
    raw = config.get("llm_chain")
    if not isinstance(raw, dict):
        if raw not in (None, "", {}):
            logger.warning("model chain: llm_chain is not a mapping (%r); ignoring it", type(raw).__name__)
        return None

    entries = raw.get(role)
    if entries is None:
        return None
    if not isinstance(entries, list) or not entries:
        logger.warning("model chain: llm_chain[%r] is empty or not a list; using the default chain", role)
        return None

    legs: list[ChainLeg] = []
    for entry in entries:
        if not isinstance(entry, dict):
            logger.warning("model chain: llm_chain[%r] holds a non-object leg; using the default chain", role)
            return None
        try:
            legs.append(ChainLeg(str(entry.get("provider", "")), str(entry.get("model", ""))))
        except ValueError as exc:
            logger.warning(
                "model chain: llm_chain[%r] has an invalid leg (%s); using the default chain",
                role,
                exc,
            )
            return None
    return legs


def _credentialed_providers() -> frozenset[str]:
    """Which vendors hold a credential. Isolated so the chain can be tested."""
    try:
        from ai.gateway.providers import credentialed_providers

        return frozenset(credentialed_providers())
    except Exception as exc:
        # Fail closed: if we cannot tell which providers are credentialed, do
        # not assume any are. That biases toward promoting the local leg, which
        # is the safe direction — a weaker answer beats no answer.
        logger.error("chain: could not read credentialed providers (%s)", exc)
        return frozenset()


def _local_is_ready() -> bool:
    """Whether the local runtime can ACTUALLY answer, measured now.

    Deliberately not `providers.local_inference_enabled()`, which returns
    `is_credentialed("ollama")` — and "credentialed" for ollama means
    `OLLAMA_BASE_URL` is a non-empty string. **A string is not a server.**
    Promoting the local leg on that evidence would replace a chain that cannot
    answer with one that cannot answer *and claims it can*: strictly worse,
    because the caller stops looking for the real problem.

    `LocalModelRuntime.is_ready()` probes. A probe that raises is evidence of no
    server, not of an unknown state, so this is False and says so.
    """
    try:
        from ai.local_model import get_local_model_runtime

        return bool(get_local_model_runtime().is_ready())
    except Exception as exc:
        logger.warning("chain: local readiness probe unavailable (%s); treating as not ready", exc)
        return False


#: What the `vision` role's local leg runs when nothing names one. The text
#: model cannot see; handing it an image gets a confident answer about nothing.
DEFAULT_LOCAL_VISION_MODEL: Final = "llava"


def _models_told_to_pull() -> tuple[str, ...]:
    """`LOCAL_MODEL_NAMES` — what `ai.local_model` pulls at startup, in order.

    Read here rather than imported so the chain stays importable on its own;
    the parsing is the same (comma-separated, blanks dropped).
    """
    import os

    raw = os.getenv("LOCAL_MODEL_NAMES", "") or ""
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _is_vision_family(model: str) -> bool:
    from ai.gateway.adapters import OLLAMA_VISION_FAMILIES

    return model.split(":", 1)[0].strip().lower() in OLLAMA_VISION_FAMILIES


def _local_leg(config: dict, role: str = "reasoning") -> ChainLeg:
    """The optional on-hardware leg. Its identifier is configurable; its position is not.

    Which model, most specific first:

    * vision: `llm_local_vision_model`, then `OLLAMA_VISION_MODEL`, then the
      first vision-capable name in `LOCAL_MODEL_NAMES`, then `llava`.
    * every other role: `llm_local_model`, then `OLLAMA_MODEL`, then the first
      text model in `LOCAL_MODEL_NAMES`, then `llama3`.

    `LOCAL_MODEL_NAMES` is in the list because it is what the runtime PULLS. A
    chain naming `llama3` on a box that pulled `qwen2.5:3b` asks Ollama for a
    model it does not have, and every local answer is a 404.
    """
    import os

    pulled = _models_told_to_pull()
    if role == "vision":
        model = (
            str(config.get("llm_local_vision_model", "") or "").strip()
            or (os.getenv("OLLAMA_VISION_MODEL", "") or "").strip()
            or next((name for name in pulled if _is_vision_family(name)), "")
            or DEFAULT_LOCAL_VISION_MODEL
        )
    else:
        saved = str(config.get("llm_local_model", "") or "").strip()
        from_env = (os.getenv("OLLAMA_MODEL", "") or "").strip() or next(
            (name for name in pulled if not _is_vision_family(name)), ""
        )
        # The platform config merges its defaults in, so a saved "llama3" and
        # an untouched default are indistinguishable. An operator who told the
        # runtime to pull something else has said more than the default has,
        # so the default yields to it; any OTHER saved value is a deliberate
        # choice and wins.
        model = saved if saved and saved != DEFAULT_LOCAL_MODEL else (from_env or saved or DEFAULT_LOCAL_MODEL)
    return ChainLeg(LOCAL_PROVIDER, model)


#: Local models that are candidates but not pulled at startup — typically the
#: owner's own GGUF imports (`scripts/import_unsloth_gguf.py`). Comma-separated.
LOCAL_MODEL_FALLBACKS_ENV: Final = "LOCAL_MODEL_FALLBACKS"
#: More local legs than this only adds time before the retrieval fallback.
MAX_LOCAL_LEGS: Final = 4


def _local_legs(config: dict, role: str = "reasoning") -> list[ChainLeg]:
    """Every local model that may answer `role`, in order, without duplicates.

    Owner decision 2026-12-07: the owner's own model and Ollama's are both
    candidates. First the one `_local_leg` names (`llm_local_model` /
    `OLLAMA_MODEL`), then the other text models in `LOCAL_MODEL_NAMES`, then
    `LOCAL_MODEL_FALLBACKS`. One model configured gives exactly one leg, as
    before. The vision role keeps its single vision leg: a text model handed an
    image is skipped anyway.
    """
    first = _local_leg(config, role)
    if role == "vision":
        return [first]
    names = [first.model]
    extra = (os.getenv(LOCAL_MODEL_FALLBACKS_ENV, "") or "").split(",")
    for name in [*_models_told_to_pull(), *(part.strip() for part in extra)]:
        if name and not _is_vision_family(name) and name not in names:
            names.append(name)
    return [ChainLeg(LOCAL_PROVIDER, name) for name in names[:MAX_LOCAL_LEGS]]


def _sovereign_local_endpoint() -> bool:
    """Local-only may reach loopback or an explicitly approved deployment host.

    An arbitrary OLLAMA_BASE_URL is not proof of local inference. A cluster
    operator may explicitly name its internal Ollama service via
    OLLAMA_LOCAL_ONLY_HOSTS; wildcards and URL credentials are never accepted.
    Network policy must still enforce the deployment boundary.
    """
    try:
        parsed = urlsplit(os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        return False
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        return False
    try:
        if ipaddress.ip_address(host).is_loopback:
            return True
    except ValueError:
        logger.debug("Local inference host is a hostname; checking the explicit host allowlist")
    approved = {item.strip().lower() for item in os.getenv("OLLAMA_LOCAL_ONLY_HOSTS", "").split(",") if item.strip()}
    return host == "localhost" or host in approved


def _truthy(value: object) -> bool:
    """Config arrives from JSON, a form, or an env var; "false" is not True."""
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def resolve_chain(role: str) -> tuple[ChainLeg, ...]:
    """The ordered chain for `role`, honouring stored settings.

    An unknown role raises rather than silently resolving to something: picking
    a model for a caller who asked for a role nobody defined is exactly the kind
    of quiet default this module exists to remove.

    Precedence, most specific first:

    1. `llm_local_only` -- the privacy mode. A ceiling, not a preference: it
       overrides an explicitly configured hosted chain, because a deployment
       that must not egress prompts must not egress them by way of a setting
       somebody else edited.
    2. `llm_chain[role]` -- the ordered per-role editor (plan Task 14).
    3. `llm_provider`/`llm_model` and `llm_fallback_*` -- the original two
       fields, which apply to `reasoning` only. Kept working because they are
       what D8's fix bound, and a superadmin's saved settings must not stop
       taking effect because a newer field exists.
    4. The committed defaults.

    `llm_local_enabled` then appends the local leg LAST, never first.
    """
    if role not in DEFAULT_CHAINS:
        raise ValueError(f"unknown model role: {role!r}; expected one of {sorted(DEFAULT_CHAINS)}")

    config = _stored_config()

    if _truthy(config.get("llm_local_only")):
        # No hosted leg at all -- not even as a fallback, which would egress
        # exactly when the operator is least watching.
        if not _sovereign_local_endpoint():
            logger.error("chain[%s]: local-only endpoint is not approved; refusing inference", role)
            return ()
        return tuple(_local_legs(config, role))

    legs = _configured_legs(config, role)
    if legs is None:
        legs = list(DEFAULT_CHAINS[role])
        if role == "reasoning":
            primary = _leg_from(config, "llm_provider", "llm_model")
            fallback = _leg_from(config, "llm_fallback_provider", "llm_fallback_model")
            if primary is not None:
                legs = [primary] + [leg for leg in legs if leg != primary]
            if fallback is not None:
                legs = [legs[0]] + [fallback] + [leg for leg in legs[1:] if leg != fallback]

    if _truthy(config.get("llm_local_enabled")) and not any(leg.provider == LOCAL_PROVIDER for leg in legs):
        legs = [*legs, *_local_legs(config, role)]

    # ── Local as primary ────────────────────────────────────────────────────
    #
    # Owner requirement, 2026-09-10: the AI must be active without an API token
    # rather than waiting for one. Measured before this existed, with every
    # credential unset, all four roles resolved to chains with ZERO answerable
    # legs — the local runtime was on the box and in no chain, because the
    # policy was "optional and never a primary".
    #
    # Two routes, and they are different things:
    #
    #   llm_local_first  — a deliberate preference. Local leads; the hosted legs
    #                      stay behind it. (`llm_local_only` remains the
    #                      exclusive privacy mode and is untouched.)
    #   automatic        — a floor, not a preference. When NO leg in the chain
    #                      is credentialed, a ready local runtime goes first
    #                      rather than leaving the platform with no AI at all.
    #                      A credentialed provider keeps the lead, so a
    #                      deployment paying for a frontier model is never
    #                      quietly downgraded because ollama happens to be up.
    #
    # Both routes require the readiness PROBE, not the env var — see
    # `_local_is_ready`. A preference cannot make an absent server respond.
    # A ready local runtime is worth having as a last resort even when it does
    # not lead: if every hosted leg fails, a weaker answer beats none, and local
    # inference egresses nothing. Previously it joined only when a superadmin
    # set `llm_local_enabled`, so a deployment that never touched that setting
    # lost the AI entirely the moment its providers went down.
    # One fresh readiness measurement per decision: repeating a network
    # probe cannot improve this decision and delays every local-first turn.
    local_ready = _local_is_ready()
    if local_ready and not any(leg.provider == LOCAL_PROVIDER for leg in legs):
        legs = [*legs, *_local_legs(config, role)]

    wants_local_first = _truthy(config.get("llm_local_first"))
    nothing_else_can_answer = not any(leg.provider in _credentialed_providers() for leg in legs)

    if (wants_local_first or nothing_else_can_answer) and local_ready:
        local = _local_legs(config, role)
        if legs[: len(local)] != local:
            legs = local + [leg for leg in legs if leg not in local]
            if nothing_else_can_answer and not wants_local_first:
                logger.warning(
                    "chain[%s]: no credentialed provider — leading with the local model. "
                    "Capability is materially lower than a hosted frontier model; set an "
                    "API key to restore it.",
                    role,
                )

    return tuple(legs)


def _leg_from(config: dict, provider_key: str, model_key: str) -> ChainLeg | None:
    provider = str(config.get(provider_key, "") or "").strip()
    model = str(config.get(model_key, "") or "").strip()
    if not provider or not model:
        return None
    return ChainLeg(provider, model)


def resolve_embedding_model() -> ChainLeg | None:
    """The embedding model actually permitted by the egress policy."""
    config = _stored_config()
    if _truthy(config.get("llm_local_only")):
        return _local_leg(config) if _sovereign_local_endpoint() else None
    model = str(config.get("llm_embedding_model", "") or "").strip()
    default = DEFAULT_CHAINS["embedding"][0]
    return ChainLeg(default.provider, model) if model else default


__all__ = [
    "DEFAULT_CHAINS",
    "DEFAULT_LOCAL_MODEL",
    "DEFAULT_LOCAL_VISION_MODEL",
    "LOCAL_PROVIDER",
    "ChainLeg",
    "egress_policy_state",
    "resolve_chain",
    "resolve_embedding_model",
    "should_fall_through",
]
