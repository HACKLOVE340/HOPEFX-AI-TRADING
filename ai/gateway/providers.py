# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which vendors this deployment can actually reach — as booleans, never keys.

`ai.gateway.chain` says which model *should* answer. This module says which
vendor *could*, and the two are different things worth being able to see apart:
a chain whose second and third legs have no credentials has a fallback on paper
and one leg in practice, which is exactly the condition the fallback exists to
survive. The AI Core page reports it for that reason.

**A credential's presence is reported; its value never leaves this process.**
`credentialed_providers()` returns names, `reachability()` returns booleans, and
neither ever returns, logs, or embeds the key itself. The env var *names* are
public — they are already in `.env.example` — so naming them is safe and makes
an unconfigured deployment diagnosable without anyone reading a secret.
"""

from __future__ import annotations

import logging
import os
from typing import Final

#: Provider name -> the env vars any one of which credentials it. Ollama is
from ai.gateway.vendors import OPENAI_COMPATIBLE as _VENDORS

logger = logging.getLogger(__name__)

#: credentialed by a base URL rather than a key: local inference has no vendor
#: account. It leads the chain only when no hosted leg is credentialed
#: (`ai/gateway/chain.py`, "Local as primary") or when `llm_local_first` is set.
CREDENTIAL_ENV: Final[dict[str, tuple[str, ...]]] = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "google": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "ollama": ("OLLAMA_BASE_URL",),
    # The OpenAI-compatible vendors (Moonshot/Kimi, Qwen, DeepSeek, Mistral,
    # Groq, xAI, OpenRouter, Together) are generated from the one table that
    # also drives their adapters, so a vendor cannot be credentialable without
    # being callable — or callable without being credentialable.
    **{name: (vendor.key_env,) for name, vendor in _VENDORS.items()},
}


def is_credentialed(provider: str) -> bool:
    """True when at least one of `provider`'s credential vars is set and non-empty."""
    if provider == "ollama":
        # Ollama is a local provider. Its default loopback endpoint needs no
        # credential or OLLAMA_BASE_URL entry; readiness is the real evidence
        # that the provider can answer.
        try:
            from ai.local_model import get_local_model_runtime

            if get_local_model_runtime().is_ready():
                return True
        except Exception as exc:
            # Not ready is the same answer as an error here, but the error is still logged.
            logger.debug("local model readiness unavailable for %s: %s", provider, exc)
    return any(os.getenv(name, "").strip() for name in CREDENTIAL_ENV.get(provider, ()))


def credentialed_providers() -> frozenset[str]:
    """Every provider this deployment holds a credential for."""
    return frozenset(name for name in CREDENTIAL_ENV if is_credentialed(name))


def reachability() -> dict[str, bool]:
    """Every known provider mapped to whether it is credentialed.

    Reported for all of them, not only the configured ones: "google is not
    configured" is the answer to why the third leg never answers, and omitting
    it turns a diagnosable gap into a silent one.
    """
    return {name: is_credentialed(name) for name in CREDENTIAL_ENV}


def local_inference_enabled() -> bool:
    """Whether the optional on-hardware provider is configured at all."""
    return is_credentialed("ollama")


__all__ = [
    "CREDENTIAL_ENV",
    "credentialed_providers",
    "is_credentialed",
    "local_inference_enabled",
    "reachability",
]
