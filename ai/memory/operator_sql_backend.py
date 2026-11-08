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
import uuid
from datetime import UTC, datetime
from typing import Any

from ai.memory.provenance import content_digest
from ai.memory.tiers import DEFAULT_CHANNEL, LIMITS, MEMORY_ENTRY_VERSION

logger = logging.getLogger(__name__)


class SqlOperatorMemoryBackend:
    """Persist durable operator tiers in `ai_operator_memory`."""

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def write_entry(self, entry: dict[str, Any]) -> bool:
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
            row.proposal_id = entry.get("proposal_id")
            row.entry_json = encoded
            session.commit()

        self._trim(entry["operator"], entry["tier"])
        return True

    def update_entry(self, entry: dict[str, Any]) -> bool:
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
            row.proposal_id = entry.get("proposal_id")
            row.entry_json = encoded
            session.commit()
        return True

    def write_proposal(self, proposal: dict[str, Any]) -> bool:
        """Persist a pending long-term proposal before returning it to the caller."""
        from database.models import OperatorMemoryProposal

        encoded = json.dumps(proposal, sort_keys=True, default=str)
        with self._session_factory() as session:
            row = (
                session.query(OperatorMemoryProposal)
                .filter(
                    OperatorMemoryProposal.proposal_id == proposal["id"],
                    OperatorMemoryProposal.operator == proposal["operator"],
                )
                .one_or_none()
            )
            if row is None:
                row = OperatorMemoryProposal(
                    proposal_id=proposal["id"],
                    operator=proposal["operator"],
                )
                session.add(row)
            row.proposal_json = encoded
            session.commit()
        return True

    def read_proposals(self, *, operator: str) -> list[dict[str, Any]]:
        from database.models import OperatorMemoryProposal

        with self._session_factory() as session:
            rows = (
                session.query(OperatorMemoryProposal)
                .filter(OperatorMemoryProposal.operator == operator)
                .order_by(
                    OperatorMemoryProposal.created_at.desc(),
                    OperatorMemoryProposal.id.desc(),
                )
                .all()
            )
            return [proposal for row in rows if (proposal := self._decode_proposal(row)) is not None]

    def approve_proposal(
        self,
        *,
        proposal_id: str,
        operator: str,
        approved_at: str,
    ) -> dict[str, Any] | None:
        """Atomically move one owned proposal into long-term memory."""
        from sqlalchemy.exc import IntegrityError

        from database.models import OperatorMemoryEntry, OperatorMemoryProposal

        with self._session_factory() as session:
            proposal_row = (
                session.query(OperatorMemoryProposal)
                .filter(
                    OperatorMemoryProposal.proposal_id == proposal_id,
                    OperatorMemoryProposal.operator == operator,
                )
                .with_for_update()
                .one_or_none()
            )
            if proposal_row is None:
                return None
            proposal = self._decode_proposal(proposal_row)
            if proposal is None:
                return None

            entry = {
                "id": f"m{uuid.uuid4().hex}",
                "tier": "long_term",
                "operator": operator,
                "kind": proposal["kind"],
                "value": proposal["value"],
                "source": proposal["source"],
                "at": datetime.now(UTC).isoformat(),
                "approved_by": operator,
                "approved_at": approved_at,
                "proposal_id": proposal_id,
                # Carry the proposal's scope and provenance into the fact, as
                # the in-process path does. A proposal written before these
                # fields existed belongs to its operator's own workspace.
                "workspace_id": proposal.get("workspace_id") or operator,
                "channel": proposal.get("channel") or DEFAULT_CHANNEL,
                "tenant_id": operator,
                "scope": "long_term:operator",
                "version": MEMORY_ENTRY_VERSION,
                "digest": content_digest(proposal["value"]),
            }
            session.add(
                OperatorMemoryEntry(
                    entry_id=entry["id"],
                    proposal_id=proposal_id,
                    operator=operator,
                    tier="long_term",
                    kind=entry["kind"],
                    session_id=None,
                    entry_json=json.dumps(entry, sort_keys=True, default=str),
                )
            )
            session.delete(proposal_row)
            try:
                session.commit()
            except IntegrityError:
                # Another worker may have approved the same proposal first.
                # The unique proposal_id on durable memory makes that retry a
                # clean false rather than a duplicate long-term fact.
                session.rollback()
                return None
            return entry

    def reject_proposal(self, *, proposal_id: str, operator: str) -> bool:
        from database.models import OperatorMemoryProposal

        with self._session_factory() as session:
            removed = (
                session.query(OperatorMemoryProposal)
                .filter(
                    OperatorMemoryProposal.proposal_id == proposal_id,
                    OperatorMemoryProposal.operator == operator,
                )
                .delete(synchronize_session=False)
            )
            session.commit()
            return bool(removed)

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
        """Delete durable tier entries and pending proposals for one operator."""
        from database.models import OperatorMemoryEntry, OperatorMemoryProposal

        with self._session_factory() as session:
            removed_entries = (
                session.query(OperatorMemoryEntry)
                .filter(OperatorMemoryEntry.operator == operator)
                .delete(synchronize_session=False)
            )
            removed_proposals = (
                session.query(OperatorMemoryProposal)
                .filter(OperatorMemoryProposal.operator == operator)
                .delete(synchronize_session=False)
            )
            session.commit()
            return int((removed_entries or 0) + (removed_proposals or 0))

    @staticmethod
    def _decode_proposal(row: Any) -> dict[str, Any] | None:
        try:
            value = json.loads(row.proposal_json)
        except (TypeError, ValueError):
            logger.error("ai.memory: unparseable operator-memory proposal id=%s", row.id)
            return None
        if not isinstance(value, dict) or value.get("operator") != row.operator:
            logger.error("ai.memory: operator-memory proposal id=%s failed scope validation", row.id)
            return None
        return value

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
                    session.query(OperatorMemoryEntry).filter(OperatorMemoryEntry.id.in_(ids)).delete(
                        synchronize_session=False
                    )
                    session.commit()
        except Exception:
            logger.exception("ai.memory: durable operator-memory trim failed for tier=%s", tier)


__all__ = ["SqlOperatorMemoryBackend"]
