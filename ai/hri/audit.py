# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Interaction audit log: append-only, hash-chained, in memory. Records; never acts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AuditEntry:
    seq: int
    at: float
    kind: str
    actor: str
    device_id: str
    detail: dict[str, Any]
    prev_hash: str
    hash: str


def _digest(seq: int, at: float, kind: str, actor: str, device_id: str, detail: dict[str, Any], prev: str) -> str:
    body = json.dumps([seq, at, kind, actor, device_id, detail, prev], sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


class InteractionAuditLog:
    GENESIS = "0" * 64

    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    def record(self, at: float, kind: str, actor: str, device_id: str, **detail: Any) -> AuditEntry:
        if not kind.strip() or not actor.strip():
            raise ValueError("an audit entry needs a kind and an actor")
        prev = self._entries[-1].hash if self._entries else self.GENESIS
        seq = len(self._entries)
        entry = AuditEntry(
            seq,
            at,
            kind,
            actor,
            device_id,
            dict(detail),
            prev,
            _digest(seq, at, kind, actor, device_id, dict(detail), prev),
        )
        self._entries.append(entry)
        return entry

    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    def verify(self) -> bool:
        prev = self.GENESIS
        for i, e in enumerate(self._entries):
            if (
                e.seq != i
                or e.prev_hash != prev
                or e.hash != _digest(e.seq, e.at, e.kind, e.actor, e.device_id, e.detail, prev)
            ):
                return False
            prev = e.hash
        return True
