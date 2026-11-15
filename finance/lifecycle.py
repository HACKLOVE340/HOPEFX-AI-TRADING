# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/lifecycle.py
=====================
Lifecycle state machines for strategies, models, and agents.

Every lifecycle follows the same pattern: an explicit state enum, a
validated transition table, and a transition method that refuses
invalid transitions and records the change. A component does not
receive production capabilities simply because it starts — it must
pass through each lifecycle stage.

**Strategy lifecycle:**
    RESEARCH → BACKTESTED → OOS_VALIDATED → RISK_REVIEWED → APPROVED
    → SHADOW → PAPER → PRODUCTION_ELIGIBLE → MONITORED
    → SUSPENDED / RETIRED

**Model lifecycle:**
    TRAINING → EVALUATED → APPROVED → DEPLOYED → MONITORED
    → ROLLED_BACK / RETIRED

**Agent lifecycle:**
    REGISTERED → CONFIGURED → EVALUATED → APPROVED → ACTIVE
    → MONITORED → SUSPENDED / RETIRED
"""

from __future__ import annotations

import enum
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


# ── Strategy Lifecycle ──────────────────────────────────────────────────────


class StrategyStatus(enum.Enum):
    RESEARCH = "research"
    BACKTESTED = "backtested"
    OOS_VALIDATED = "oos_validated"
    RISK_REVIEWED = "risk_reviewed"
    APPROVED = "approved"
    SHADOW = "shadow"
    PAPER = "paper"
    PRODUCTION_ELIGIBLE = "production_eligible"
    MONITORED = "monitored"
    SUSPENDED = "suspended"
    RETIRED = "retired"


_STRATEGY_TRANSITIONS: dict[StrategyStatus, set[StrategyStatus]] = {
    StrategyStatus.RESEARCH: {StrategyStatus.BACKTESTED, StrategyStatus.RETIRED},
    StrategyStatus.BACKTESTED: {StrategyStatus.OOS_VALIDATED, StrategyStatus.RETIRED},
    StrategyStatus.OOS_VALIDATED: {StrategyStatus.RISK_REVIEWED, StrategyStatus.RETIRED},
    StrategyStatus.RISK_REVIEWED: {StrategyStatus.APPROVED, StrategyStatus.RETIRED},
    StrategyStatus.APPROVED: {StrategyStatus.SHADOW, StrategyStatus.PAPER, StrategyStatus.RETIRED},
    StrategyStatus.SHADOW: {StrategyStatus.PAPER, StrategyStatus.RETIRED},
    StrategyStatus.PAPER: {StrategyStatus.PRODUCTION_ELIGIBLE, StrategyStatus.RETIRED},
    StrategyStatus.PRODUCTION_ELIGIBLE: {StrategyStatus.MONITORED, StrategyStatus.SUSPENDED, StrategyStatus.RETIRED},
    StrategyStatus.MONITORED: {StrategyStatus.SUSPENDED, StrategyStatus.RETIRED},
    StrategyStatus.SUSPENDED: {StrategyStatus.MONITORED, StrategyStatus.RETIRED},
    StrategyStatus.RETIRED: set(),
}


# ── Model Lifecycle ──────────────────────────────────────────────────────────


class ModelStatus(enum.Enum):
    TRAINING = "training"
    EVALUATED = "evaluated"
    APPROVED = "approved"
    DEPLOYED = "deployed"
    MONITORED = "monitored"
    ROLLED_BACK = "rolled_back"
    RETIRED = "retired"


_MODEL_TRANSITIONS: dict[ModelStatus, set[ModelStatus]] = {
    ModelStatus.TRAINING: {ModelStatus.EVALUATED, ModelStatus.RETIRED},
    ModelStatus.EVALUATED: {ModelStatus.APPROVED, ModelStatus.RETIRED},
    ModelStatus.APPROVED: {ModelStatus.DEPLOYED, ModelStatus.RETIRED},
    ModelStatus.DEPLOYED: {ModelStatus.MONITORED, ModelStatus.ROLLED_BACK, ModelStatus.RETIRED},
    ModelStatus.MONITORED: {ModelStatus.ROLLED_BACK, ModelStatus.RETIRED},
    ModelStatus.ROLLED_BACK: {ModelStatus.RETIRED},
    ModelStatus.RETIRED: set(),
}


# ── Agent Lifecycle ─────────────────────────────────────────────────────────


class AgentStatus(enum.Enum):
    REGISTERED = "registered"
    CONFIGURED = "configured"
    EVALUATED = "evaluated"
    APPROVED = "approved"
    ACTIVE = "active"
    MONITORED = "monitored"
    SUSPENDED = "suspended"
    RETIRED = "retired"


_AGENT_TRANSITIONS: dict[AgentStatus, set[AgentStatus]] = {
    AgentStatus.REGISTERED: {AgentStatus.CONFIGURED, AgentStatus.RETIRED},
    AgentStatus.CONFIGURED: {AgentStatus.EVALUATED, AgentStatus.RETIRED},
    AgentStatus.EVALUATED: {AgentStatus.APPROVED, AgentStatus.RETIRED},
    AgentStatus.APPROVED: {AgentStatus.ACTIVE, AgentStatus.RETIRED},
    AgentStatus.ACTIVE: {AgentStatus.MONITORED, AgentStatus.SUSPENDED, AgentStatus.RETIRED},
    AgentStatus.MONITORED: {AgentStatus.SUSPENDED, AgentStatus.RETIRED},
    AgentStatus.SUSPENDED: {AgentStatus.MONITORED, AgentStatus.RETIRED},
    AgentStatus.RETIRED: set(),
}


# ── Generic Lifecycle Manager ────────────────────────────────────────────────


class LifecycleError(Exception):
    """Raised when a lifecycle transition is invalid."""


@dataclass
class LifecycleRecord:
    """A recorded lifecycle state and its transition history."""

    component_id: str
    component_type: str  # "strategy", "model", "agent"
    current_status: Any  # enum value
    status: Any = field(default=None)  # alias for current_status
    transitions: list[dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "component_id": self.component_id,
            "component_type": self.component_type,
            "current_status": self.current_status.value if hasattr(self.current_status, "value") else str(self.current_status),
            "transition_count": len(self.transitions),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class LifecycleManager:
    """Manages lifecycle state transitions for strategies, models, and agents.

    Each component type has its own enum and transition table. The
    manager validates every transition against the table and refuses
    invalid ones. It does not enforce that a component has passed
    through all required stages — that is the caller's responsibility
    (e.g., a strategy cannot reach PRODUCTION_ELIGIBLE without passing
    through PAPER, but the manager will allow the transition if the
    caller asserts the prerequisite stages were completed).
    """

    _TRANSITION_TABLES: dict[str, dict] = {
        "strategy": _STRATEGY_TRANSITIONS,
        "model": _MODEL_TRANSITIONS,
        "agent": _AGENT_TRANSITIONS,
    }

    _STATUS_ENUMS: dict[str, type] = {
        "strategy": StrategyStatus,
        "model": ModelStatus,
        "agent": AgentStatus,
    }

    def _get_table(self, component_type: str) -> dict:
        if component_type not in self._TRANSITION_TABLES:
            raise LifecycleError(f"Unknown component type: {component_type!r}")
        return self._TRANSITION_TABLES[component_type]

    def _get_enum(self, component_type: str) -> type:
        if component_type not in self._STATUS_ENUMS:
            raise LifecycleError(f"Unknown component type: {component_type!r}")
        return self._STATUS_ENUMS[component_type]

    def is_valid_transition(
        self, component_type: str, current: Any, target: Any
    ) -> bool:
        """Check whether a transition from current to target is valid."""
        table = self._get_table(component_type)
        enum_cls = self._get_enum(component_type)

        # Normalize to enum members if strings were passed
        if not isinstance(current, enum_cls):
            try:
                current = enum_cls(current)
            except ValueError:
                return False
        if not isinstance(target, enum_cls):
            try:
                target = enum_cls(target)
            except ValueError:
                return False

        return target in table.get(current, set())

    def transition(
        self,
        component_type: str,
        component_id: str,
        current: Any,
        target: Any,
        *,
        actor: str = "system",
        reason: str = "",
    ) -> LifecycleRecord:
        """Validate and record a lifecycle transition.

        Returns a LifecycleRecord with the new state. Raises
        LifecycleError if the transition is invalid.
        """
        table = self._get_table(component_type)
        enum_cls = self._get_enum(component_type)

        # Normalize
        if not isinstance(current, enum_cls):
            current = enum_cls(current)
        if not isinstance(target, enum_cls):
            target = enum_cls(target)

        if target not in table.get(current, set()):
            raise LifecycleError(
                f"Invalid lifecycle transition for {component_type} {component_id}: "
                f"{current.value} → {target.value}. "
                f"Allowed: {[s.value for s in table.get(current, set())]}"
            )

        record = LifecycleRecord(
            component_id=component_id,
            component_type=component_type,
            current_status=target,
        )
        record.transitions.append(
            {
                "from": current.value,
                "to": target.value,
                "actor": actor,
                "reason": reason,
                "at": datetime.now(UTC).isoformat(),
            }
        )
        record.updated_at = datetime.now(UTC)

        logger.info(
            "Lifecycle: %s %s transitioned %s → %s by %s",
            component_type,
            component_id,
            current.value,
            target.value,
            actor,
        )
        return record

    def get_allowed_transitions(self, component_type: str, current: Any) -> list[str]:
        """Return the list of allowed target states from the current state."""
        table = self._get_table(component_type)
        enum_cls = self._get_enum(component_type)
        if not isinstance(current, enum_cls):
            current = enum_cls(current)
        return [s.value for s in table.get(current, set())]


#: Module-level singleton
lifecycle_manager = LifecycleManager()
