# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hardware twin contract: state schema, sync, and command PROPOSALS only.

A twin never executes. ``propose_command`` returns a ``CommandProposal`` with
``executed=False`` and ``requires_approval=True``; the type refuses any other value.
Dispatch belongs to the device layer (``devices/``) behind its own authority gates.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


class TwinError(ValueError):
    """A twin contract was violated."""


@dataclass(frozen=True)
class StateField:
    name: str
    type: str = "float"  # float | int | bool | str
    unit: str = ""


@dataclass(frozen=True)
class CommandProposal:
    device_id: str
    command: str
    params: Mapping[str, Any]
    rationale: str
    proposed_at: float
    executed: bool = False
    requires_approval: bool = True

    def __post_init__(self) -> None:
        if self.executed:
            raise TwinError("a twin cannot execute: CommandProposal.executed must be False")
        if not self.requires_approval:
            raise TwinError("a proposal always requires approval by something other than the twin")
        if not self.rationale.strip():
            raise TwinError("a proposal needs a rationale")


@runtime_checkable
class DeviceTwin(Protocol):
    """What the platform needs from a hardware twin. Deliberately has no execute method."""

    device_id: str

    def state_schema(self) -> Mapping[str, StateField]: ...

    def sync(self, raw: Mapping[str, Any], observed_at: float) -> Any:
        """Validate raw readings against the schema; return an ``ObservedState``."""
        ...

    def propose_command(
        self, command: str, params: Mapping[str, Any], rationale: str, now: float
    ) -> CommandProposal: ...


_TYPES: dict[str, type | tuple[type, ...]] = {"float": (int, float), "int": int, "bool": bool, "str": str}


@dataclass
class DeviceTwinBase(ABC):
    """Convenience base: schema validation and proposal construction."""

    device_id: str
    allowed_commands: frozenset[str] = field(default_factory=frozenset)

    @abstractmethod
    def state_schema(self) -> Mapping[str, StateField]: ...

    def healthy(self, readings: Mapping[str, Any]) -> bool:
        """Override to say what a healthy reading set is. Default: schema-valid is healthy."""
        return True

    def sync(self, raw: Mapping[str, Any], observed_at: float) -> Any:
        from ai.twin.model import ObservedState

        schema = self.state_schema()
        readings: dict[str, Any] = {}
        for name, value in raw.items():
            spec = schema.get(name)
            if spec is None:
                raise TwinError(f"{self.device_id}: reading {name!r} is not in the state schema")
            ok = isinstance(value, _TYPES[spec.type]) and (spec.type == "bool" or not isinstance(value, bool))
            if ok and spec.type == "float" and not math.isfinite(float(value)):
                ok = False
            if not ok:
                raise TwinError(f"{self.device_id}: reading {name!r}={value!r} is not a finite {spec.type}")
            readings[name] = value
        healthy = self.healthy(readings)
        return ObservedState(
            status="healthy" if healthy else "unhealthy",
            healthy=healthy,
            observed_at=observed_at,
            detail=readings,
        )

    def propose_command(self, command: str, params: Mapping[str, Any], rationale: str, now: float) -> CommandProposal:
        if command not in self.allowed_commands:
            raise TwinError(f"{self.device_id}: {command!r} is not a command this twin can propose")
        return CommandProposal(self.device_id, command, dict(params), rationale, now)
