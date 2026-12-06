# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Division-to-action resolver for the Central Intelligence Nucleus.

Maps the nucleus's division concepts to real, registered ToolBus
actions. This replaces the hardcoded `action_map` that used action
names which do not exist on the bus (e.g. `read_system_status` when
the bus registers `system_ops.host_resources`).

The resolver works in three steps:

1. **List available actions** from the ToolBus (the bus exposes its
   registered tool names).
2. **Score each action** against the division concept and the request
   text using semantic keyword matching on the action name and the
   department's declared purpose.
3. **Return the best match** — the action whose name and department
   best align with the division and the request.

If no action matches, the resolver returns `None` and the nucleus
reports a failed task with a precise reason: no registered handler
matches this division.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

_MIN_RESOLVE_SCORE = 2.0

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DivisionActionMatch:
    """A resolved action for a division, with its match score."""

    action_name: str
    department: str
    score: float
    reason: str


#: Division concept → candidate action-name substrings.
#: These are substrings that, when found in a registered ToolBus
#: action name, indicate the action belongs to this division.
#: The resolver scores every registered action against these.
_DIVISION_ACTION_HINTS: dict[str, frozenset[str]] = {
    "system": frozenset(
        {
            "system_ops",
            "host_resources",
            "service_health",
            "recent_failures",
            "model_serving",
            "platform_status",
            "engine",
            "infra",
        }
    ),
    "model": frozenset(
        {
            "model_serving",
            "score_regime",
            "walk_forward",
            "run_backtest",
            "forecast",
            "predict",
            "ml",
            "eval",
            "inference",
        }
    ),
    "capability": frozenset(
        {
            "capabilit",
            "readiness",
            "registry",
            "surface",
            "council",
            "directory",
            "department",
        }
    ),
    "risk": frozenset(
        {
            "risk",
            "drawdown",
            "position_size",
            "derisk",
            "kill_switch",
            "pause",
            "resume",
            "block_deploy",
        }
    ),
    "market": frozenset(
        {
            "market",
            "regime",
            "score_regime",
            "backtest",
            "news",
            "sentiment",
            "intel",
            "insight",
            "brain",
        }
    ),
    "memory": frozenset(
        {
            "memory",
            "recall",
            "retention",
            "policy",
            "forget",
            "notice",
            "watch",
        }
    ),
    "research": frozenset(
        {
            "research",
            "backtest",
            "walk_forward",
            "hypothesis",
            "literature",
            "discovery",
            "validate",
        }
    ),
    "security": frozenset(
        {
            "security",
            "redteam",
            "threat",
            "vulnerab",
            "scan_secrets",
            "broken_imports",
            "kill_switch",
            "audit",
            "sbom",
            "crypto",
        }
    ),
    "data": frozenset(
        {
            "data",
            "feed_health",
            "stale_sources",
            "forecast",
            "statistic",
            "metric",
            "simulate",
            "predict",
        }
    ),
    "engineering": frozenset(
        {
            "engineering",
            "code",
            "debug",
            "test",
            "api",
            "database",
            "infrastructure",
            "scan_secrets",
            "run_tests",
            "walk_code",
            "propose_fix",
            "broken_imports",
        }
    ),
    "creative": frozenset(
        {
            "creative",
            "image",
            "video",
            "audio",
            "design",
            "story",
            "multimedia",
            "frontend_design",
            "web_artifacts",
            "dashboard_builder",
            "viz_generator",
            "algorithmic_art",
        }
    ),
    "business": frozenset(
        {
            "business",
            "strategy",
            "product",
            "marketing",
            "content",
            "seo",
            "social",
            "finance",
            "dcf",
            "pitch",
            "pricing",
            "client_operations",
            "sop",
        }
    ),
    "quality": frozenset(
        {
            "quality",
            "verify",
            "validate",
            "check",
            "audit",
            "acceptance",
            "gate",
            "test",
        }
    ),
}


class DivisionActionResolver:
    """Resolves division concepts to real ToolBus actions.

    Queries the ToolBus for its registered tool names, then scores
    each against the division's action hints. The best-scoring action
    is returned. If no action scores above the threshold, the resolver
    returns `None` so the caller can report a precise failure.
    """

    def __init__(self, bus: Any | None = None) -> None:
        self._bus = bus

    def resolve(
        self,
        division: str,
        request: str = "",
    ) -> DivisionActionMatch | None:
        """Resolve a division to the best-matching registered action.

        Returns a `DivisionActionMatch` with the action name, the
        matched department, the score, and a human-readable reason.
        Returns `None` if no registered action matches.
        """
        hints = _DIVISION_ACTION_HINTS.get(division, frozenset())
        if not hints:
            return None

        actions = self._list_actions()
        if not actions:
            return None

        request_lower = request.lower()
        best: DivisionActionMatch | None = None
        best_score = 0.0

        for action_name in actions:
            action_lower = action_name.lower()
            # Score: count how many hint substrings appear in the action name
            hint_hits = sum(1 for hint in hints if hint in action_lower)

            # Bonus: if the request text also mentions the hint, add weight
            request_bonus = sum(1 for hint in hints if hint in request_lower and hint in action_lower)

            score = float(hint_hits * 2 + request_bonus)

            if score > best_score:
                # Extract the department prefix (before the dot)
                department = action_name.split(".")[0] if "." in action_name else "unknown"
                best_score = score
                best = DivisionActionMatch(
                    action_name=action_name,
                    department=department,
                    score=score,
                    reason=(
                        f"Action '{action_name}' matches division "
                        f"'{division}' (hint score: {hint_hits}, "
                        f"request bonus: {request_bonus})"
                    ),
                )

        # Threshold: at least 2 hint hits (one strong match)
        if best is not None and best_score >= _MIN_RESOLVE_SCORE:
            return best

        return None

    def _list_actions(self) -> list[str]:
        """Get the registered tool names from the ToolBus.

        The ToolBus stores registered handlers in `_tools`. We
        read that directly rather than adding a new API method, to
        keep the bus interface unchanged.
        """
        bus = self._bus
        if bus is None:
            try:
                from ai.tools.bus import get_default_bus

                bus = get_default_bus()
            except Exception:
                return []

        if bus is None:
            return []

        tools = getattr(bus, "_tools", None)
        if tools is None:
            return []

        return list(tools.keys())

    def resolve_all(
        self,
        divisions: list[str],
        request: str = "",
    ) -> dict[str, DivisionActionMatch | None]:
        """Resolve multiple divisions at once.

        Returns a dict mapping each division to its resolved action
        (or None if no match). Useful for planning a full pipeline
        before dispatching.
        """
        return {div: self.resolve(div, request) for div in divisions}
