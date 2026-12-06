# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""config/governance.py
======================
Configuration governance for HOPEFX.

Configuration is currently scattered across ``config/``, environment
variables, and ``api/superadmin/feature_flags.py``. This module
centralizes configuration with:

- **Owner** — every config key has a named owner responsible for it.
- **Environment** — each key is declared for which environments it applies.
- **Validation** — values are validated against type and constraints.
- **Change history** — every change is recorded with who, when, and why.

This is the configuration governance layer mandated by Stage 6 of
the audit execution plan.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
import enum
from typing import Any

logger = logging.getLogger(__name__)


class ConfigEnv(enum.Enum):
    """Deployment environments."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


@dataclass
class ConfigKey:
    """A governed configuration key definition."""

    name: str
    type: type  # str, int, float, bool, json
    owner: str  # responsible team or individual
    default: Any = None
    required: bool = False
    description: str = ""
    environments: list[ConfigEnv] = field(
        default_factory=lambda: [ConfigEnv.DEVELOPMENT, ConfigEnv.TEST, ConfigEnv.STAGING, ConfigEnv.PRODUCTION]
    )
    constraints: dict[str, Any] = field(default_factory=dict)  # e.g. {"min": 0, "max": 100}

    def validate(self, value: Any) -> tuple[bool, str]:
        """Validate a value against the key's type and constraints.

        Returns (is_valid, error_message).
        """
        # Type check
        if value is None:
            if self.required:
                return False, f"Config '{self.name}' is required but got None"
            return True, ""

        if self.type is str and not isinstance(value, str):
            return False, f"Config '{self.name}' must be str, got {type(value).__name__}"
        if self.type is int and not isinstance(value, int):
            return False, f"Config '{self.name}' must be int, got {type(value).__name__}"
        if self.type is float and not isinstance(value, (int, float)):
            return False, f"Config '{self.name}' must be float, got {type(value).__name__}"
        if self.type is bool and not isinstance(value, bool):
            return False, f"Config '{self.name}' must be bool, got {type(value).__name__}"
        if self.type == json and not isinstance(value, (dict, list)):
            return False, f"Config '{self.name}' must be JSON (dict/list), got {type(value).__name__}"

        # Constraint checks
        if "min" in self.constraints and value < self.constraints["min"]:
            return False, f"Config '{self.name}' value {value} below minimum {self.constraints['min']}"
        if "max" in self.constraints and value > self.constraints["max"]:
            return False, f"Config '{self.name}' value {value} above maximum {self.constraints['max']}"
        if (
            "pattern" in self.constraints
            and isinstance(value, str)
            and not re.match(self.constraints["pattern"], value)
        ):
            return False, f"Config '{self.name}' value does not match required pattern"
        if "choices" in self.constraints and value not in self.constraints["choices"]:
            return False, (
                f"Config '{self.name}' value {value!r} not in allowed choices: {self.constraints['choices']}"
            )

        return True, ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type.__name__,
            "owner": self.owner,
            "default": self.default,
            "required": self.required,
            "description": self.description,
            "environments": [e.value for e in self.environments],
            "constraints": self.constraints,
        }


@dataclass
class ConfigChangeRecord:
    """A recorded configuration change."""

    key: str
    old_value: Any
    new_value: Any
    changed_by: str
    changed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "old_value": self.old_value,
            "new_value": self.new_value,
            "changed_by": self.changed_by,
            "changed_at": self.changed_at.isoformat(),
            "reason": self.reason,
        }


class ConfigGovernor:
    """Centralized configuration governance.

    Registers config keys with owners, validates values, and records
    change history. All configuration access goes through this
    governor — no scattered env var reads.
    """

    def __init__(self) -> None:
        self._keys: dict[str, ConfigKey] = {}
        self._values: dict[str, Any] = {}
        self._change_history: list[ConfigChangeRecord] = []

    def register(self, key: ConfigKey) -> None:
        """Register a config key definition."""
        self._keys[key.name] = key
        if key.default is not None:
            self._values[key.name] = key.default

    def get(self, name: str, env: ConfigEnv = ConfigEnv.DEVELOPMENT) -> Any:
        """Get a config value, validating it first."""
        if name not in self._keys:
            raise KeyError(f"Config key '{name}' is not registered")

        key = self._keys[name]

        if env not in key.environments:
            logger.warning(
                "Config '%s' not defined for environment %s",
                name,
                env.value,
            )

        value = self._values.get(name, key.default)
        is_valid, error = key.validate(value)
        if not is_valid:
            raise ValueError(f"Config validation failed for '{name}': {error}")

        return value

    def set(
        self,
        name: str,
        value: Any,
        *,
        changed_by: str = "system",
        reason: str = "",
    ) -> None:
        """Set a config value, validating and recording the change."""
        if name not in self._keys:
            raise KeyError(f"Config key '{name}' is not registered")

        key = self._keys[name]
        is_valid, error = key.validate(value)
        if not is_valid:
            raise ValueError(f"Config validation failed for '{name}': {error}")

        old_value = self._values.get(name)
        self._values[name] = value

        record = ConfigChangeRecord(
            key=name,
            old_value=old_value,
            new_value=value,
            changed_by=changed_by,
            reason=reason,
        )
        self._change_history.append(record)
        logger.info(
            "Config '%s' changed from %r to %r by %s (reason: %s)",
            name,
            old_value,
            value,
            changed_by,
            reason,
        )

    def get_change_history(self, key: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Get change history for a key or all keys."""
        records = [r for r in self._change_history if r.key == key] if key else self._change_history
        return [r.to_dict() for r in records[-limit:]]

    def get_all_keys(self) -> dict[str, dict[str, Any]]:
        """Get all registered config keys with their definitions."""
        return {name: key.to_dict() for name, key in self._keys.items()}

    def audit(self) -> dict[str, Any]:
        """Run a full configuration audit.

        Checks that all required keys have values, all values validate,
        and all keys have owners assigned.
        """
        issues: list[str] = []
        total = 0
        valid = 0

        for name, key in self._keys.items():
            total += 1
            value = self._values.get(name, key.default)
            is_valid, error = key.validate(value)

            if not key.owner or key.owner == "unknown":
                issues.append(f"Config '{name}' has no owner assigned")

            if not is_valid:
                issues.append(f"Config '{name}' is invalid: {error}")
            else:
                valid += 1

            if key.required and value is None:
                issues.append(f"Config '{name}' is required but has no value")

        return {
            "total_keys": total,
            "valid_keys": valid,
            "invalid_keys": total - valid,
            "issues": issues,
            "status": "clean" if not issues else "issues_found",
        }


#: Module-level singleton with HOPEFX's core config keys pre-registered
config_governor = ConfigGovernor()

# Register canonical HOPEFX config keys
config_governor.register(
    ConfigKey(
        name="trading.mode",
        type=str,
        owner="trading-ops",
        default="paper",
        required=True,
        description="Active trading mode: paper, shadow, or live",
        constraints={"choices": ["paper", "shadow", "live"]},
    )
)

config_governor.register(
    ConfigKey(
        name="risk.max_drawdown_pct",
        type=float,
        owner="risk-management",
        default=10.0,
        required=True,
        description="Maximum allowed drawdown percentage before risk halt",
        constraints={"min": 0.0, "max": 100.0},
    )
)

config_governor.register(
    ConfigKey(
        name="risk.max_daily_loss_pct",
        type=float,
        owner="risk-management",
        default=5.0,
        required=True,
        description="Maximum allowed daily loss percentage",
        constraints={"min": 0.0, "max": 100.0},
    )
)

config_governor.register(
    ConfigKey(
        name="slo.market_data_freshness_ms",
        type=int,
        owner="platform-infra",
        default=2000,
        required=True,
        description="SLO target for market data freshness in milliseconds",
        constraints={"min": 100, "max": 60000},
    )
)

config_governor.register(
    ConfigKey(
        name="dr.rto_seconds",
        type=int,
        owner="platform-infra",
        default=300,
        required=True,
        description="Disaster recovery RTO target in seconds",
        constraints={"min": 60, "max": 86400},
    )
)

config_governor.register(
    ConfigKey(
        name="dr.rpo_seconds",
        type=int,
        owner="platform-infra",
        default=60,
        required=True,
        description="Disaster recovery RPO target in seconds",
        constraints={"min": 10, "max": 86400},
    )
)
