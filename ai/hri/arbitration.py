# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Intent messages and shared-control arbitration. Human override always wins. Nothing is executed."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ai.hri.audit import InteractionAuditLog

STOP_COMMANDS = frozenset({"stop", "e_stop", "halt"})


class Principal(str, Enum):
    HUMAN = "human"
    AI = "ai"
    AUTOMATION = "automation"


@dataclass(frozen=True)
class IntentMessage:
    id: str
    principal: Principal
    actor: str  # who, concretely: user id / agent id
    device_id: str
    command: str
    params: Mapping[str, Any]
    issued_at: float
    rationale: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.actor.strip() or not self.command.strip() or not self.device_id.strip():
            raise ValueError("an intent needs id, actor, device_id and command")
        if not math.isfinite(self.issued_at):
            raise ValueError("issued_at must be finite")
        object.__setattr__(self, "principal", Principal(self.principal))
        if self.principal is not Principal.HUMAN and not self.rationale.strip():
            raise ValueError("a non-human intent needs a rationale")

    @property
    def is_stop(self) -> bool:
        return self.command in STOP_COMMANDS


@dataclass(frozen=True)
class ArbitrationDecision:
    device_id: str
    winner: IntentMessage | None
    rejected: tuple[tuple[IntentMessage, str], ...]
    reason: str
    executed: bool = False  # always False: arbitration selects, it does not act

    def __post_init__(self) -> None:
        if self.executed:
            raise ValueError("arbitration cannot execute")


@dataclass
class SharedControlArbiter:
    """Per-device arbitration.

    Rules, in order: (1) a stop from a human or the system wins over everything and latches the
    device so non-human intents are rejected; (2) while a human override is latched, only humans
    are heard, and only a human can release it; (3) a human intent beats any non-human intent;
    (4) among equals the latest issued wins. A stop from an AI is honoured too (stopping is safe)
    but never latches control away from the human.
    """

    audit: InteractionAuditLog = field(default_factory=InteractionAuditLog)
    _override: dict[str, str] = field(default_factory=dict)

    def override_active(self, device_id: str) -> bool:
        return device_id in self._override

    def release_override(self, device_id: str, by: IntentMessage) -> None:
        if by.principal is not Principal.HUMAN:
            self.audit.record(by.issued_at, "release_refused", by.actor, device_id, why="non-human")
            raise PermissionError("only a human can release a human override")
        self._override.pop(device_id, None)
        self.audit.record(by.issued_at, "override_released", by.actor, device_id)

    def arbitrate(self, device_id: str, intents: list[IntentMessage]) -> ArbitrationDecision:
        mine = [i for i in intents if i.device_id == device_id]
        rejected: list[tuple[IntentMessage, str]] = [(i, "other_device") for i in intents if i.device_id != device_id]
        if not mine:
            return ArbitrationDecision(device_id, None, tuple(rejected), "no intents")
        stops = [i for i in mine if i.is_stop]
        humans = [i for i in mine if i.principal is Principal.HUMAN]
        winner: IntentMessage | None
        if stops:
            winner = max(stops, key=lambda i: (i.principal is Principal.HUMAN, i.issued_at))
            reason = "stop_wins"
            if any(i.principal is Principal.HUMAN for i in stops):
                self._override[device_id] = winner.actor
        elif humans:
            winner = max(humans, key=lambda i: i.issued_at)
            self._override[device_id] = winner.actor
            reason = "human_override"
        elif device_id in self._override:
            winner = None
            reason = "human_override_latched"
        else:
            winner = max(mine, key=lambda i: i.issued_at)
            reason = "latest_wins"
        for i in mine:
            if i is winner:
                continue
            if winner is None:
                rejected.append((i, "human_override_latched"))
            elif i.principal is not Principal.HUMAN and winner.principal is Principal.HUMAN:
                rejected.append((i, "overridden_by_human"))
            else:
                rejected.append((i, "superseded"))
        decision = ArbitrationDecision(device_id, winner, tuple(rejected), reason)
        self.audit.record(
            max(i.issued_at for i in mine),
            "arbitrated",
            winner.actor if winner else "arbiter",
            device_id,
            reason=reason,
            winner=winner.id if winner else None,
            rejected=[(i.id, why) for i, why in rejected],
        )
        return decision
