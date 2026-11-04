# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BOPS row 15: zero retention is a property of the leg, not a promise in a doc.

The reference behaviour says conversations are not retained for training. Three
different things get called "zero retention", and only one of them is this
module's business:

1.  **what we store.** `ai/gateway/audit.py` already keeps a SHA-256 of the
    prompt and never the prompt, so our own record holds no conversation. That
    is measured separately and is not claimed here.
2.  **what the vendor keeps after the call.** That is a contract, not code. No
    amount of Python makes a hosted API forget a request, and an adapter that
    asserted otherwise would be the exact failure AGENTS.md names — a control
    that cannot fail is not a control.
3.  **which legs this deployment is willing to send a prompt to.** That is a
    routing decision, it is ours, and it is the one implemented below.

## What is enforced

`AI_ZERO_RETENTION=1` turns the requirement on. A leg is then permitted only if
its posture is `zero`, and the posture of a hosted vendor is `zero` only when the
deployment has *declared* it — `AI_ZERO_RETENTION_PROVIDERS=anthropic,openai` —
which is the owner writing down a contract they hold. A local adapter
(`ollama`, or an OpenAI-compatible endpoint the operator runs themselves) is
`zero` by construction: nothing leaves the machine, so there is nothing to
declare.

The default posture is `standard`, and the default requirement is off. Both
defaults are the fail-closed side of the honest statement: this platform cannot
tell whether a vendor honoured a retention term, so it must not present
"probably fine" as "zero".

When the requirement is on and no leg qualifies, the call is refused with
`retention_not_zero` rather than sent to a leg that does not qualify. A
deployment that asked for zero retention and got a standard one anyway has been
lied to by its own routing.

Every refusal is recorded in the attempt list the audit already stores, so
"which legs were excluded, and why" is answerable after the fact.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

#: Postures a leg can hold. `zero` is a claim about the contract the deployment
#: holds with that vendor; `standard` is the absence of such a claim.
POSTURES: tuple[str, ...] = ("zero", "standard")

#: The posture a leg holds when nothing says otherwise. Fail-closed: an adapter
#: nobody has taught otherwise is assumed to retain.
DEFAULT_POSTURE = "standard"

#: Adapters that are zero-retention by construction — the request never leaves
#: this machine, so there is no third party to hold anything.
LOCAL_PROVIDERS: frozenset[str] = frozenset({"ollama", "local"})

#: The provider key an OpenAI-compatible self-hosted endpoint is registered
#: under. Separate from `openai` on purpose: a self-hosted vLLM does have zero
#: retention, and api.openai.com does not unless the deployment holds the term.
SELF_HOSTED_COMPATIBLE = "openai_compatible"


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def is_required() -> bool:
    """Whether this deployment requires every model leg to be zero-retention."""
    return _truthy(os.environ.get("AI_ZERO_RETENTION"))


def declared_providers() -> frozenset[str]:
    """Provider keys the deployment has recorded a zero-retention term for.

    Read at call time, not import time: a deployment that adds a contract should
    not need a redeploy order to be believed, and a test that changes the
    environment must see the change.
    """
    raw = os.environ.get("AI_ZERO_RETENTION_PROVIDERS", "")
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def posture_of(provider_key: str, provider: object | None = None) -> str:
    """The retention posture of one leg, from what this deployment can prove.

    Order matters. An adapter's own declaration is the vendor's own statement
    about itself, so it is read first; the deployment's declaration is next,
    because a contract can extend further than a code default; local is last and
    unconditional, because it is a property of the transport rather than a term
    in a document.
    """
    key = (provider_key or "").strip().lower()
    declared = getattr(provider, "retention_posture", None)
    if isinstance(declared, str) and declared in POSTURES:
        return declared
    if key in declared_providers():
        return "zero"
    if key in LOCAL_PROVIDERS:
        return "zero"
    return DEFAULT_POSTURE


def permits(provider_key: str, provider: object | None = None) -> tuple[bool, str]:
    """(permitted, reason). The reason names the posture, never a guess."""
    if not is_required():
        return True, "not_required"
    posture = posture_of(provider_key, provider)
    if posture == "zero":
        return True, "retention_zero"
    return False, "retention_not_zero"


def state() -> dict[str, object]:
    """What the requirement is, and what this deployment can currently honour.

    Read by the routing status the AI page renders, so an operator can see the
    difference between "zero retention is on" and "zero retention is on and
    nothing may answer" before a prompt is typed rather than after.
    """
    declared = declared_providers()
    return {
        "required": is_required(),
        "declared_providers": sorted(declared),
        "local_providers": sorted(LOCAL_PROVIDERS),
        "default_posture": DEFAULT_POSTURE,
        # Stated, because it is the honest limit of this module: the routing
        # decision is enforced, the vendor's behaviour is not observable here.
        "enforced": "which legs a prompt is sent to",
        "not_enforced": "whether a permitted vendor kept its own retention term",
        "detail": (
            "AI_ZERO_RETENTION is on: only legs declared zero-retention (or local) may answer."
            if is_required()
            else "AI_ZERO_RETENTION is off: any configured leg may answer; posture is reported."
        ),
    }


__all__ = [
    "DEFAULT_POSTURE",
    "LOCAL_PROVIDERS",
    "POSTURES",
    "SELF_HOSTED_COMPATIBLE",
    "declared_providers",
    "is_required",
    "permits",
    "posture_of",
    "state",
]
