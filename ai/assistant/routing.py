# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which model would answer, asked the way the gateway itself decides it.

Before this, every AI page decided "is AI available?" its own way, and most of
them asked the wrong question. ``api/chat.py``, ``api/brain.py``'s chat,
strategy generation, ``/status`` and ``/health`` all called
``_detect_llm_backend()``, which reads ``ANTHROPIC_API_KEY`` and
``OPENAI_API_KEY`` and nothing else. The gateway behind them routes across
Anthropic, OpenAI, Google, eight OpenAI-compatible vendors and a local Ollama
leg, in an order a superadmin edits on AI Core — none of which those pages
could see. A local-only deployment, which is exactly what the owner runs, was
reported everywhere as "no LLM backend configured".

This module answers from the same two facts the gateway uses: the chain
``resolve_chain(role)`` returns, and the adapters ``build_providers()`` builds.
If the gateway would serve a request, this says so; if it would not, this says
why, in words an operator can act on. Vendor names and booleans only — never a
key, never a URL.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: What to do when nothing can answer. Names every route to a working model,
#: including the one that needs no account at all.
NO_MODEL_HELP = (
    "No AI model is reachable on this deployment. Any one of these fixes it: "
    "run a local model with Ollama (set LOCAL_MODEL_AUTOSTART=true and LOCAL_MODEL_NAMES=llama3, "
    "or point OLLAMA_BASE_URL at a running server); or set a vendor key such as ANTHROPIC_API_KEY, "
    "OPENAI_API_KEY or GOOGLE_API_KEY — hosted vendors also need a superadmin to save the platform "
    "configuration with 'local only' switched off."
)

VISION_HELP = (
    "No model that can see images is reachable. Pull a vision model locally "
    "(for example `ollama pull llava`, or set OLLAMA_VISION_MODEL) or configure a vision-capable "
    "vendor (GOOGLE_API_KEY, ANTHROPIC_API_KEY or OPENAI_API_KEY) in the vision chain on AI Core."
)


def providers() -> dict[str, Any]:
    """The adapters the gateway would build right now (including a ready local runtime)."""
    from ai.gateway.adapters import build_providers

    try:
        return build_providers()
    except Exception as exc:  # a status read must never fail the page
        logger.warning("assistant routing: could not build providers (%s)", exc)
        return {}


#: BOPS row 12: what the chat can do with a picture, answered per capability.
#:
#: Understanding and generation are different capabilities and only one of them
#: is built. The workbench generates TEXT (charts are drawn from data the
#: platform already holds); there is no image-synthesis leg in the gateway, no
#: adapter declares one, and `api/ai_core.py` states the refusal boundary in the
#: same words. So this reports what the adapters actually expose rather than a
#: constant: add an adapter with `supports_image_generation = True` and the
#: answer changes with it, which is what makes the "no" a measurement.
IMAGE_GENERATION_HELP = (
    "No image-generation model is configured. Drawing a picture needs a vendor that synthesises "
    "images (or a local diffusion model); the gateway routes text and vision requests only. "
    "Charts and diagrams are drawn from platform data instead, and an attached image can still be read."
)


def image_generation_status() -> dict[str, Any]:
    """Whether any configured adapter can synthesise an image, and why not.

    Text-to-image is reported per adapter that was actually built, so an
    unconfigured deployment and one whose image vendor is missing a key give
    different answers.
    """
    built = providers()
    capable = sorted(name for name, adapter in built.items() if getattr(adapter, "supports_image_generation", False))
    return {
        "available": bool(capable),
        "providers": capable,
        "detail": None if capable else IMAGE_GENERATION_HELP,
    }


def answerable_providers() -> frozenset[str]:
    """Vendor names that hold an adapter right now."""
    return frozenset(providers())


def _first_answerable(role: str, built: dict[str, Any], *, needs_images: bool = False):
    from ai.gateway.chain import resolve_chain
    from ai.gateway.client import _leg_sees_images

    for leg in resolve_chain(role):
        adapter = built.get(leg.provider)
        if adapter is None:
            continue
        if needs_images and not _leg_sees_images(adapter, leg.model):
            continue
        return leg
    return None


def can_answer(role: str = "reasoning") -> bool:
    """Whether the gateway has at least one leg it could dispatch for `role`."""
    try:
        return _first_answerable(role, providers()) is not None
    except Exception as exc:
        logger.warning("assistant routing: chain for %s unavailable (%s)", role, exc)
        return False


def vision_leg():
    """The first leg that could actually look at an image, or None."""
    try:
        return _first_answerable("vision", providers(), needs_images=True)
    except Exception as exc:
        logger.warning("assistant routing: vision chain unavailable (%s)", exc)
        return None


#: A readiness probe slower than this marks a local model slow (seconds).
SLOW_PROBE_S = 2.0

#: Last-attempt reasons that mean the model was too slow, not absent.
_SLOW_REASONS = frozenset({"timeout"})


def _same_model(wanted: str, listed: str) -> bool:
    """Ollama lists `llama3:latest` for a model asked for as `llama3`."""

    def norm(name: str) -> str:
        name = name.strip()
        return name if ":" in name else f"{name}:latest"

    return norm(wanted) == norm(listed)


def candidates(built: dict[str, Any], egress: dict[str, Any], probe: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Every model that could answer chat, in the order it would be tried, with its state.

    Owner decision 2026-12-07: the owner sees which model answers and why the
    others do not. States: ``ready``, ``slow`` (the probe or its last real
    attempt timed out / was slow), ``not_pulled`` (the server does not list
    it), ``unreachable``, ``not_configured`` (no adapter), and
    ``blocked_by_egress`` (a hosted vendor with a key the egress policy does
    not let answer). ``answering`` marks the first ``ready`` one; when none
    is ready, the first ``slow`` one is tried. Built only from measurements
    already taken — nothing here generates text or opens a new connection.
    Names and milliseconds only, never a URL or key.
    """
    from ai.gateway import breakers
    from ai.gateway.chain import LOCAL_PROVIDER, _credentialed_providers, resolve_chain
    from ai.gateway.client import breaker_key, leg_outcomes

    outcomes = leg_outcomes()
    rows: list[dict[str, Any]] = []
    legs = list(resolve_chain("reasoning"))
    for leg in legs:
        last = outcomes.get((leg.provider, leg.model))
        row: dict[str, Any] = {
            "provider": leg.provider,
            "model": leg.model,
            "local": leg.provider == LOCAL_PROVIDER,
            "probe_ms": None,
            "last_attempt": last,
        }
        if leg.provider not in built:
            state = "not_configured"
        elif leg.provider == LOCAL_PROVIDER:
            if probe is not None and probe.get("took_s") is not None:
                row["probe_ms"] = round(float(probe["took_s"]) * 1000, 1)
            listed = probe.get("models") if probe else None
            if probe is None or not probe.get("reachable"):
                state = "unreachable"
            elif listed is not None and not any(_same_model(leg.model, name) for name in listed):
                state = "not_pulled"
            elif breakers.is_open(breaker_key(leg)):
                state = "unreachable"
            elif (last and last.get("reason") in _SLOW_REASONS) or float(probe.get("took_s") or 0) > SLOW_PROBE_S:
                state = "slow"
            else:
                state = "ready"
        else:
            state = "unreachable" if breakers.is_open(breaker_key(leg)) else "ready"
        row["state"] = state
        rows.append(row)

    if not egress.get("hosted_allowed"):
        in_chain = {leg.provider for leg in legs}
        for provider in sorted(_credentialed_providers() - in_chain - {LOCAL_PROVIDER}):
            rows.append(
                {
                    "provider": provider,
                    "model": None,
                    "local": False,
                    "probe_ms": None,
                    "last_attempt": None,
                    "state": "blocked_by_egress",
                }
            )

    answering = next((r for r in rows if r["state"] == "ready"), None) or next(
        (r for r in rows if r["state"] == "slow"), None
    )
    for row in rows:
        row["answering"] = row is answering
    return rows


def routing_status() -> dict[str, Any]:
    """Everything an AI page needs to tell the user who will answer, and why not.

    Shape (all JSON-safe)::

        {"available": bool, "backend": str|None, "model": str|None,
         "chain": {role: [{"provider", "model", "ready"}]},
         "vision": {"available": bool, "provider": str|None, "model": str|None},
         "local": {"ready": bool},
         "egress": {"state": str, "hosted_allowed": bool, "detail": str},
         "retention": {"required": bool, "declared_providers": [str], ...},
         "detail": str|None}

    Each chain entry also carries `retention` (that leg's posture) and
    `retention_permitted`, because "configured" and "allowed to answer" stopped
    being the same fact when a deployment turned the requirement on.
    """
    from ai.gateway import retention
    from ai.gateway.chain import DEFAULT_CHAINS, _local_is_ready, egress_policy_state, resolve_chain

    built = providers()
    chains: dict[str, list[dict[str, Any]]] = {}
    for role in DEFAULT_CHAINS:
        try:
            chains[role] = [
                {
                    "provider": leg.provider,
                    "model": leg.model,
                    "ready": leg.provider in built,
                    # Row 15's control, shown per leg: a leg listed as ready but
                    # excluded by the retention requirement is a different fact
                    # from one that is ready and will answer.
                    "retention": retention.posture_of(leg.provider, built.get(leg.provider)),
                    "retention_permitted": retention.permits(leg.provider, built.get(leg.provider))[0],
                }
                for leg in resolve_chain(role)
            ]
        except Exception as exc:
            logger.warning("assistant routing: chain %s unavailable (%s)", role, exc)
            chains[role] = []

    try:
        first = _first_answerable("reasoning", built)
    except Exception as exc:  # a status read must never fail the page
        logger.warning("assistant routing: reasoning chain unavailable (%s)", exc)
        first = None
    try:
        sight = _first_answerable("vision", built, needs_images=True)
    except Exception:
        sight = None
    try:
        egress = egress_policy_state()
    except Exception as exc:
        egress = {"state": "unknown", "hosted_allowed": False, "detail": f"egress policy unreadable ({exc})"}
    local_ready = bool(_local_is_ready())
    try:
        from ai.local_model import last_probe

        # The measurement behind `ready`: when, how long it took, and the
        # reason it failed (the adapter's words — never a URL or key).
        local_probe = last_probe()
    except Exception:
        local_probe = None

    detail = None
    if first is None:
        detail = NO_MODEL_HELP
        if not egress.get("hosted_allowed") and any(p != "ollama" for p in built):
            # A key IS set but the policy forbids using it — say that, not "set a key".
            detail = str(egress.get("detail")) + " " + NO_MODEL_HELP

    return {
        "available": first is not None,
        "backend": first.provider if first else None,
        "model": first.model if first else None,
        "chain": chains,
        "vision": {
            "available": sight is not None,
            "provider": sight.provider if sight else None,
            "model": sight.model if sight else None,
        },
        "local": {"ready": local_ready, "probe": local_probe},
        "candidates": _safe_candidates(built, egress, local_probe),
        "retention": retention.state(),
        "egress": {
            "state": egress.get("state"),
            "hosted_allowed": bool(egress.get("hosted_allowed")),
            "detail": egress.get("detail"),
        },
        "detail": detail,
    }


def _safe_candidates(built: dict[str, Any], egress: dict[str, Any], probe: dict[str, Any] | None) -> list:
    try:
        return candidates(built, egress, probe)
    except Exception as exc:  # a status read must never fail the page
        logger.warning("assistant routing: candidates unavailable (%s)", exc)
        return []


__all__ = [
    "candidates",
    "IMAGE_GENERATION_HELP",
    "NO_MODEL_HELP",
    "image_generation_status",
    "VISION_HELP",
    "answerable_providers",
    "can_answer",
    "providers",
    "routing_status",
    "vision_leg",
]
