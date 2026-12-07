"""Startup wiring for the shared-PPO advisory (WP-6, audit P1-2).

``core.signal_engine._attach_shared_rl_advisory`` reads two app_state hooks,
``shared_rl_context_provider`` and ``shared_rl_advisory_sink``. Nothing assigned
them, so ``SHARED_RL_ADVISORY_ENABLED=true`` did nothing. This module builds them.

Still advisory only and default off:

* Wired only when ``SHARED_RL_ADVISORY_ENABLED`` is true AND
  ``SHARED_RL_ADVISORY_TENANT_ID`` names the tenant whose human-activated
  candidate may be served. No tenant, no wiring: the provider never guesses one.
* The provider reports a position only when it can verify it. With no shared
  engine there is no shared book, so the state is flat. An engine whose position
  cannot be read raises, and the signal engine skips the advisory.
* The sink stores the advisory in a bounded per-tenant buffer on app_state and
  logs it. It calls no broker, OMS or risk API.
"""

from __future__ import annotations

import logging
import os
from collections import deque
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

MAX_ADVISORIES_PER_TENANT = 200


def advisory_enabled() -> bool:
    return os.getenv("SHARED_RL_ADVISORY_ENABLED", "false").strip().lower() in ("1", "true", "yes")


def make_context_provider(app_state: Any, tenant_id: str):
    def provider(symbol: str, _data: dict[str, Any]) -> dict[str, Any]:
        engine = getattr(app_state, "engine", None)
        position, unrealized, steps = 0, 0.0, 0
        if engine is not None:
            getter = getattr(engine, "get_position", None)
            if not callable(getter):
                raise ValueError("shared engine exposes no get_position; position cannot be verified")
            pos = getter(symbol)
            if pos is not None:
                raise ValueError("shared engine holds a position whose state is not mapped; advisory skipped")
        return {
            "tenant_id": tenant_id,
            "decision_at": datetime.now(UTC).isoformat(),
            "position": position,
            "unrealized_return": unrealized,
            "steps_held": steps,
        }

    return provider


def make_advisory_sink(app_state: Any):
    store: dict[str, deque] = getattr(app_state, "shared_rl_advisories", None) or {}
    app_state.shared_rl_advisories = store

    def sink(tenant_id: str, symbol: str, advisory: dict[str, Any]) -> None:
        if advisory.get("recommendation_only") is not True:
            raise ValueError("refusing an advisory not marked recommendation_only")
        store.setdefault(tenant_id, deque(maxlen=MAX_ADVISORIES_PER_TENANT)).append(dict(advisory))
        logger.info(
            "Shared PPO advisory (recommendation only) for %s %s: %s", tenant_id, symbol, advisory.get("action")
        )

    return sink


def wire(app_state: Any) -> bool:
    """Assign the hooks when enabled and a tenant is named. Returns whether it wired."""
    if not advisory_enabled():
        return False
    tenant = os.getenv("SHARED_RL_ADVISORY_TENANT_ID", "").strip()
    if not tenant:
        logger.warning("SHARED_RL_ADVISORY_ENABLED is set but SHARED_RL_ADVISORY_TENANT_ID is empty; not wired")
        return False
    app_state.shared_rl_context_provider = make_context_provider(app_state, tenant)
    app_state.shared_rl_advisory_sink = make_advisory_sink(app_state)
    return True
