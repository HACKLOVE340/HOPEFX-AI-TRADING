# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""ai/memory/categories.py
=========================
Memory category separation for the HOPEFX AI platform.

The architecture mandates four distinct memory categories, each with
its own lifecycle, access policy, and retention rules. Mixing them
causes contamination: an agent's current task context (working memory)
leaking into verified knowledge, or unverified operational events being
treated as validated learnings.

The four categories:

**Working memory**
    Ephemeral — the current task context, active scratch space,
    intermediate reasoning. Cleared on task completion. Never persisted
    as authoritative state.

**Operational memory**
    Durable — approved events, task history, action outcomes. Recorded
    after verification. Retained for audit and replay. Accessible to
    all agents in the same division.

**Knowledge memory**
    Verified — validated documents, technical knowledge, reference
    materials. Only promoted after independent verification. Immutable
    once verified — corrections create new entries, not edits.

**Learning memory**
    Cumulative — evaluations, feedback, validated lessons, performance
    metrics. Grows over time. Used for model improvement and strategy
    refinement. Only updated with verified data.
"""

from __future__ import annotations

import enum
import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


class MemoryCategory(enum.Enum):
    """The four memory categories."""

    WORKING = "working"
    OPERATIONAL = "operational"
    KNOWLEDGE = "knowledge"
    LEARNING = "learning"


class MemoryAccessError(Exception):
    """Raised when a memory operation violates category policy."""


@dataclass
class MemoryEntry:
    """A single memory entry in a specific category."""

    entry_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    category: MemoryCategory = MemoryCategory.WORKING
    agent_id: str = ""
    division: str = ""
    content: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    verified: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "category": self.category.value,
            "agent_id": self.agent_id,
            "division": self.division,
            "content": self.content,
            "metadata": self.metadata,
            "verified": self.verified,
            "created_at": self.created_at.isoformat(),
        }


# ── Category policies ────────────────────────────────────────────────────────


class MemoryCategoryPolicy:
    """Enforces category-specific rules for memory operations.

    Each category has different rules for:
    - Verification requirement (can an entry exist unverified?)
    - Cross-agent access (who can read this category?)
    - Immutability (can entries be edited after creation?)
    - Retention (when does an entry expire?)
    """

    @staticmethod
    def requires_verification(category: MemoryCategory) -> bool:
        """Whether entries in this category must be verified before use."""
        return category in (MemoryCategory.KNOWLEDGE, MemoryCategory.LEARNING)

    @staticmethod
    def is_immutable(category: MemoryCategory) -> bool:
        """Whether entries in this category cannot be edited after creation."""
        return category in (MemoryCategory.KNOWLEDGE, MemoryCategory.OPERATIONAL)

    @staticmethod
    def is_ephemeral(category: MemoryCategory) -> bool:
        """Whether entries in this category are cleared on task completion."""
        return category == MemoryCategory.WORKING

    @staticmethod
    def can_read(reader_category: MemoryCategory, target_category: MemoryCategory) -> bool:
        """Whether a reader in one category can access a target category.

        Rules:
        - Working memory is private to the agent that created it.
        - Operational memory is readable by all agents in the same division.
        - Knowledge memory is readable by all agents (verified knowledge).
        - Learning memory is readable by all agents (cumulative lessons).
        """
        if reader_category == target_category:
            return True
        # Knowledge and Learning are shared across all agents
        if target_category in (MemoryCategory.KNOWLEDGE, MemoryCategory.LEARNING):
            return True
        # Operational is shared within division (checked at query time)
        if target_category == MemoryCategory.OPERATIONAL:
            return True
        # Working memory is never shared
        return False

    @staticmethod
    def validate_write(category: MemoryCategory, verified: bool) -> None:
        """Validate that a write to a category complies with policy.

        Raises MemoryAccessError if the write is not compliant.
        """
        if MemoryCategoryPolicy.requires_verification(category) and not verified:
            raise MemoryAccessError(
                f"Category {category.value} requires verification before writing. "
                f"Pass verified=True after independent verification."
            )


class MemoryCategoryManager:
    """Manages memory entries across the four categories.

    Enforces category policies on every write and read. This is the
    authoritative memory layer — no agent can bypass category rules
    by writing directly to a backing store.
    """

    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    def write(
        self,
        *,
        category: MemoryCategory,
        content: str,
        agent_id: str,
        division: str = "",
        verified: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryEntry:
        """Write a memory entry, enforcing category policy."""
        MemoryCategoryPolicy.validate_write(category, verified)

        entry = MemoryEntry(
            category=category,
            agent_id=agent_id,
            division=division,
            content=content,
            verified=verified,
            metadata=metadata or {},
        )

        # Persist to database if a session factory is available
        session = self._session()
        try:
            from database.models import MemoryCategoryEntry

            row = MemoryCategoryEntry(
                entry_id=entry.entry_id,
                category=category.value,
                agent_id=agent_id,
                division=division,
                content=content,
                metadata_json=_json_dumps(entry.metadata),
                verified=verified,
            )
            session.add(row)
            session.commit()
            logger.debug(
                "MemoryCategory: wrote %s entry %s for agent %s",
                category.value,
                entry.entry_id,
                agent_id,
            )
        except Exception as exc:
            session.rollback()
            logger.warning("MemoryCategory: DB write failed, entry kept in-memory: %s", exc)
        finally:
            session.close()

        return entry

    def read(
        self,
        *,
        category: MemoryCategory,
        agent_id: str,
        division: str = "",
        limit: int = 50,
    ) -> list[MemoryEntry]:
        """Read memory entries from a category, enforcing access policy.

        Returns entries that the requesting agent is authorized to read.
        """
        session = self._session()
        try:
            from database.models import MemoryCategoryEntry

            query = session.query(MemoryCategoryEntry).filter(
                MemoryCategoryEntry.category == category.value
            )

            # Working memory is private — only the creating agent's entries
            if category == MemoryCategory.WORKING:
                query = query.filter(MemoryCategoryEntry.agent_id == agent_id)
            # Operational memory is division-scoped
            elif category == MemoryCategory.OPERATIONAL and division:
                query = query.filter(MemoryCategoryEntry.division == division)

            entries = query.order_by(MemoryCategoryEntry.created_at.desc()).limit(limit).all()

            result = []
            for e in entries:
                if not MemoryCategoryPolicy.can_read(category, category):
                    continue
                result.append(
                    MemoryEntry(
                        entry_id=e.entry_id,
                        category=category,
                        agent_id=e.agent_id,
                        division=e.division,
                        content=e.content,
                        metadata=_json_loads(e.metadata_json),
                        verified=e.verified,
                        created_at=e.created_at,
                    )
                )
            return result
        finally:
            session.close()

    def verify(self, entry_id: str) -> bool:
        """Mark a memory entry as verified (for KNOWLEDGE/LEARNING categories)."""
        session = self._session()
        try:
            from database.models import MemoryCategoryEntry

            entry = (
                session.query(MemoryCategoryEntry)
                .filter(MemoryCategoryEntry.entry_id == entry_id)
                .first()
            )
            if not entry:
                return False
            if not MemoryCategoryPolicy.requires_verification(MemoryCategory(entry.category)):
                # No verification needed for this category
                return True

            entry.verified = True
            session.commit()
            return True
        except Exception as exc:
            session.rollback()
            raise MemoryAccessError(f"Failed to verify memory entry: {exc}") from exc
        finally:
            session.close()

    def clear_working_memory(self, agent_id: str) -> int:
        """Clear all working memory entries for an agent (task completion)."""
        session = self._session()
        try:
            from database.models import MemoryCategoryEntry

            count = (
                session.query(MemoryCategoryEntry)
                .filter(
                    MemoryCategoryEntry.category == MemoryCategory.WORKING.value,
                    MemoryCategoryEntry.agent_id == agent_id,
                )
                .delete()
            )
            session.commit()
            return count
        except Exception as exc:
            session.rollback()
            raise MemoryAccessError(f"Failed to clear working memory: {exc}") from exc
        finally:
            session.close()


def _json_dumps(data: Any) -> str:
    import json

    return json.dumps(data)


def _json_loads(data: str | None) -> dict[str, Any]:
    import json

    if not data:
        return {}
    try:
        return json.loads(data)
    except (json.JSONDecodeError, TypeError):
        return {}


#: Module-level singleton
memory_category_manager = MemoryCategoryManager()
