# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable SQL storage for operator-scoped memory tiers.

Department memory answers "what has this specialist observed?" and is keyed by
department. This store answers "what does the AI retain for this operator?" and
is keyed by operator, tier and optional session. Keeping them separate prevents
an operator deletion from pretending it can delete a department-wide record.

Working memory is deliberately never written here. A restart interrupts the
turn, so restoring its scratchpad would violate the tier's retention contract.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ai.memory.tiers import LIMITS

logger = logging.getLogger(__name__)


class SqlOperatorMemoryBackend:
    """Persist durable operator tiers in `ai_operator_memory`."""

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def write_entry(self, entry: dict[str, Any]) -> None:
        """Insert one durable entry, or update the same id on retry."""
        from database.models import OperatorMemoryEntry

        if entry.get("tier") == "working":
            raise ValueError("working memory must never be durable")

        encoded = json.dumps(entry, sort_keys=True, default=str)
        with self._session_factory() as session:
            row = (
                session.query(OperatorMemoryEntry)
                .filter(
                    OperatorMemoryEntry.entry_id == entry["id"],
                    OperatorMemoryEntry.operator == entry["operator"],
                )
                .one_or_none()
            )
            if row is None:
                row = OperatorMemoryEntry(entry_id=entry["id"], operator=entry["operator"])
                session.add(row)
            row.tier = entry["tier"]
            row.kind = entry["kind"]
            row.session_id = entry.get("session_id")
            row.entry_json = encoded
            session.commit()

        self._trim(entry["operator"], entry["tier"])

    def update_entry(self, entry: dict[str, Any]) -> None:
        """Persist a governed correction; missing ids are refused."""
        from database.models import OperatorMemoryEntry

        encoded = json.dumps(entry, sort_keys=True, default=str)
        with self._session_factory() as session:
            row = (
                session.query(OperatorMemoryEntry)
                .filter(
                    OperatorMemoryEntry.entry_id == entry["id"],
                    OperatorMemoryEntry.operator == entry["operator"],
                )
                .one_or_none()
            )
            if row is None:
                raise LookupError("durable memory entry does not exist")
            row.kind = entry["kind"]
            row.session_id = entry.get("session_id")
            row.entry_json = encoded
            session.commit()

    def find_entry(self, *, entry_id: str, operator: str) -> dict[str, Any] | None:
        from database.models import OperatorMemoryEntry

        with self._session_factory() as session:
            row = (
                session.query(OperatorMemoryEntry)
                .filter(
                    OperatorMemoryEntry.entry_id == entry_id,
                    OperatorMemoryEntry.operator == operator,
                )
                .one_or_none()
            )
            return self._decode(row) if row is not None else None

    def read_entries(
        self,
        *,
        operator: str,
        tier: str,
        kind: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        from database.models import OperatorMemoryEntry

        with self._session_factory() as session:
            query = session.query(OperatorMemoryEntry).filter(
                OperatorMemoryEntry.operator == operator,
                OperatorMemoryEntry.tier == tier,
            )
            if kind:
                query = query.filter(OperatorMemoryEntry.kind == kind)
            rows = (
                query.order_by(OperatorMemoryEntry.created_at.desc(), OperatorMemoryEntry.id.desc())
                .limit(max(0, limit))
                .all()
            )
            return [entry for row in rows if (entry := self._decode(row)) is not None]

    def delete_scope(
        self,
        *,
        operator: str,
        tiers: tuple[str, ...],
        session_id: str | None = None,
    ) -> int:
        """Delete durable rows at a lifecycle boundary."""
        from database.models import OperatorMemoryEntry

        with self._session_factory() as session:
            query = session.query(OperatorMemoryEntry).filter(
                OperatorMemoryEntry.operator == operator,
                OperatorMemoryEntry.tier.in_(tiers),
            )
            if session_id is not None:
                query = query.filter(OperatorMemoryEntry.session_id == session_id)
            removed = query.delete(synchronize_session=False)
            session.commit()
            return int(removed or 0)

    def delete_operator(self, *, operator: str) -> int:
        """Delete every durable tier entry belonging to one operator."""
        from database.models import OperatorMemoryEntry

        with self._session_factory() as session:
            removed = (
                session.query(OperatorMemoryEntry)
                .filter(OperatorMemoryEntry.operator == operator)
                .delete(synchronize_session=False)
            )
            session.commit()
            return int(removed or 0)

    @staticmethod
    def _decode(row: Any) -> dict[str, Any] | None:
        try:
            value = json.loads(row.entry_json)
        except (TypeError, ValueError):
            logger.error("ai.memory: unparseable operator-memory row id=%s", row.id)
            return None
        if not isinstance(value, dict):
            logger.error("ai.memory: operator-memory row id=%s is not an object", row.id)
            return None
        # The indexed owner/tier are authoritative. Refuse a payload whose copy
        # disagrees rather than handing a cross-owner row to the caller.
        if value.get("operator") != row.operator or value.get("tier") != row.tier:
            logger.error("ai.memory: operator-memory row id=%s failed scope validation", row.id)
            return None
        return value

    def _trim(self, operator: str, tier: str) -> None:
        """Enforce the same bounded-retention contract as the in-process deque."""
        from database.models import OperatorMemoryEntry

        limit = LIMITS[tier]
        try:
            with self._session_factory() as session:
                stale = (
                    session.query(OperatorMemoryEntry.id)
                    .filter(
                        OperatorMemoryEntry.operator == operator,
                        OperatorMemoryEntry.tier == tier,
                    )
                    .order_by(OperatorMemoryEntry.created_at.desc(), OperatorMemoryEntry.id.desc())
                    .offset(limit)
                    .all()
                )
                ids = [row_id for (row_id,) in stale]
                if ids:
                    session.query(OperatorMemoryEntry).filter(
                        OperatorMemoryEntry.id.in_(ids)
                    ).delete(synchronize_session=False)
                    session.commit()
        except Exception:
            logger.exception("ai.memory: durable operator-memory trim failed for tier=%s", tier)


__all__ = ["SqlOperatorMemoryBackend"]
