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


def routing_status() -> dict[str, Any]:
    """Everything an AI page needs to tell the user who will answer, and why not.

    Shape (all JSON-safe)::

        {"available": bool, "backend": str|None, "model": str|None,
         "chain": {role: [{"provider", "model", "ready"}]},
         "vision": {"available": bool, "provider": str|None, "model": str|None},
         "local": {"ready": bool},
         "egress": {"state": str, "hosted_allowed": bool, "detail": str},
         "detail": str|None}
    """
    from ai.gateway.chain import DEFAULT_CHAINS, _local_is_ready, egress_policy_state, resolve_chain

    built = providers()
    chains: dict[str, list[dict[str, Any]]] = {}
    for role in DEFAULT_CHAINS:
        try:
            chains[role] = [
                {"provider": leg.provider, "model": leg.model, "ready": leg.provider in built}
                for leg in resolve_chain(role)
            ]
        except Exception as exc:
            logger.warning("assistant routing: chain %s unavailable (%s)", role, exc)
            chains[role] = []

    first = _first_answerable("reasoning", built)
    try:
        sight = _first_answerable("vision", built, needs_images=True)
    except Exception:
        sight = None
    try:
        egress = egress_policy_state()
    except Exception as exc:
        egress = {"state": "unknown", "hosted_allowed": False, "detail": f"egress policy unreadable ({exc})"}
    local_ready = bool(_local_is_ready())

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
        "local": {"ready": local_ready},
        "egress": {
            "state": egress.get("state"),
            "hosted_allowed": bool(egress.get("hosted_allowed")),
            "detail": egress.get("detail"),
        },
        "detail": detail,
    }


__all__ = [
    "NO_MODEL_HELP",
    "VISION_HELP",
    "answerable_providers",
    "can_answer",
    "providers",
    "routing_status",
    "vision_leg",
]
