"""The pinned-card workspace: references to saved turns, owned by the token's subject.

A pin is (conversation, message, tool index). It is never a copy of a card's
figures: on every read the card is rebuilt from the saved turn's tool outcome
and re-validated (``validator.attach``), dated when that turn ran, and marked
stale, because a pin is a past reading and not a live one. The card offers
"re-read" (``rerun_tool``) for a fresh one.

Rules, as for ``ai/assistant/conversations.py``:

* Every read and write takes ``owner`` and filters on it. Someone else's pin,
  message or conversation reads exactly like one that does not exist.
* A pin whose saved turn no longer builds a valid card is not returned.
* A workspace holds at most ``MAX_PINS``.

Synchronous on an injected session factory; route callers use ``asyncio.to_thread``.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

#: Most pins one owner's workspace holds.
MAX_PINS = 50
#: Highest tool index a pin may name (a turn runs at most a few lookups).
MAX_TOOL_INDEX = 15


class PinLimitReached(Exception):
    """The owner's workspace already holds ``MAX_PINS``."""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat() if value is not None else None


@dataclass(frozen=True)
class PinView:
    pin_id: str
    conversation_id: str
    message_id: str
    tool_index: int
    pinned_at: str | None
    #: When the pinned turn ran: the reading's date, not the pin's.
    read_at: str | None
    #: The saved tool outcome with its re-validated, stale-marked ``ui`` card.
    outcome: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _as_pinned(outcome: dict[str, Any], read_at: str | None) -> dict[str, Any] | None:
    """The outcome with its card marked as a past reading; None if no valid card results."""
    from ai.generative_ui.validator import validate

    ui = outcome.get("ui")
    if not isinstance(ui, dict):
        return None
    card = json.loads(json.dumps(ui))
    when = "an earlier turn"
    if read_at:
        try:
            when = datetime.fromisoformat(read_at).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
        except ValueError:
            when = read_at[:40]
    pinned_note = f"Pinned reading from {when}. Ask again for the current figures."
    if card.get("state") in ("ready", "stale"):
        card["state"] = "stale"
        card["state_reason"] = pinned_note
    else:  # empty / unavailable keep their own reason first; the pin's date follows it
        reason = str(card.get("state_reason") or "").strip()
        card["state_reason"] = (f"{reason} {pinned_note}" if reason else pinned_note)[:400]
    if isinstance(card.get("provenance"), dict):
        card["provenance"]["stale"] = True
    checked = validate(card)
    if checked is None:
        return None
    return {**outcome, "ui": checked}


def _card_at(row: Any, tool_index: int) -> dict[str, Any] | None:
    """The saved turn's tool outcome at ``tool_index`` with a valid pinned card, or None."""
    from ai.generative_ui.validator import attach

    try:
        tools = json.loads(row.tools_json) if row.tools_json else []
    except ValueError:
        return None
    if not isinstance(tools, list) or not 0 <= tool_index < len(tools):
        return None
    entry = tools[tool_index]
    if not isinstance(entry, dict):
        return None
    read_at = _iso(row.completed_at)
    try:
        (carded,) = attach([dict(entry)], read_at=read_at)
    except Exception:  # a pin is optional; a broken saved turn is dropped, not raised
        logger.warning("generative_ui: a pinned turn did not rebuild a card")
        return None
    if not isinstance(carded, dict):
        return None
    return _as_pinned(carded, read_at)


class WorkspaceStore:
    """Persistence for pinned cards over an injected session factory."""

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _message(session: Any, owner: str, conversation_id: str, message_id: str) -> Any:
        from database.assistant_models import AssistantConversation, AssistantMessage

        owned = (
            session.query(AssistantConversation.id)
            .filter(
                AssistantConversation.conversation_id == conversation_id,
                AssistantConversation.owner_sub == owner,
            )
            .first()
        )
        if owned is None:
            return None
        return (
            session.query(AssistantMessage)
            .filter(
                AssistantMessage.message_id == message_id,
                AssistantMessage.conversation_id == conversation_id,
                AssistantMessage.owner_sub == owner,
                AssistantMessage.role == "assistant",
            )
            .one_or_none()
        )

    def pin(self, owner: str, *, conversation_id: str, message_id: str, tool_index: int) -> PinView | None:
        """Pin one card of the owner's saved turn. None when there is no such card of theirs."""
        from database.assistant_models import AssistantWorkspacePin

        if not 0 <= int(tool_index) <= MAX_TOOL_INDEX:
            return None
        with self._session_factory() as session:
            row = self._message(session, owner, conversation_id, message_id)
            if row is None or row.status == "pending":
                return None
            outcome = _card_at(row, tool_index)
            if outcome is None:
                return None
            existing = (
                session.query(AssistantWorkspacePin)
                .filter(
                    AssistantWorkspacePin.owner_sub == owner,
                    AssistantWorkspacePin.message_id == message_id,
                    AssistantWorkspacePin.tool_index == tool_index,
                )
                .one_or_none()
            )
            if existing is None:
                count = session.query(AssistantWorkspacePin.id).filter(AssistantWorkspacePin.owner_sub == owner).count()
                if count >= MAX_PINS:
                    raise PinLimitReached(f"a workspace holds at most {MAX_PINS} pinned cards")
                existing = AssistantWorkspacePin(
                    pin_id=uuid.uuid4().hex,
                    owner_sub=owner,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    tool_index=tool_index,
                    created_at=_now(),
                )
                session.add(existing)
                session.commit()
            return PinView(
                pin_id=existing.pin_id,
                conversation_id=conversation_id,
                message_id=message_id,
                tool_index=tool_index,
                pinned_at=_iso(existing.created_at),
                read_at=_iso(row.completed_at),
                outcome=outcome,
            )

    def list_for(self, owner: str) -> list[PinView]:
        """The owner's pins, newest first, each rebuilt from its saved turn."""
        from database.assistant_models import AssistantWorkspacePin

        out: list[PinView] = []
        with self._session_factory() as session:
            pins = (
                session.query(AssistantWorkspacePin)
                .filter(AssistantWorkspacePin.owner_sub == owner)
                .order_by(AssistantWorkspacePin.id.desc())
                .limit(MAX_PINS)
                .all()
            )
            for pin in pins:
                row = self._message(session, owner, pin.conversation_id, pin.message_id)
                if row is None:
                    continue
                outcome = _card_at(row, pin.tool_index)
                if outcome is None:
                    continue
                out.append(
                    PinView(
                        pin_id=pin.pin_id,
                        conversation_id=pin.conversation_id,
                        message_id=pin.message_id,
                        tool_index=pin.tool_index,
                        pinned_at=_iso(pin.created_at),
                        read_at=_iso(row.completed_at),
                        outcome=outcome,
                    )
                )
        return out

    def unpin(self, owner: str, pin_id: str) -> bool:
        from database.assistant_models import AssistantWorkspacePin

        with self._session_factory() as session:
            deleted = (
                session.query(AssistantWorkspacePin)
                .filter(AssistantWorkspacePin.pin_id == pin_id, AssistantWorkspacePin.owner_sub == owner)
                .delete(synchronize_session=False)
            )
            session.commit()
            return bool(deleted)

    def forget_conversation(self, owner: str, conversation_id: str) -> int:
        """Remove the owner's pins into a conversation (called when it is deleted)."""
        from database.assistant_models import AssistantWorkspacePin

        with self._session_factory() as session:
            deleted = (
                session.query(AssistantWorkspacePin)
                .filter(
                    AssistantWorkspacePin.owner_sub == owner,
                    AssistantWorkspacePin.conversation_id == conversation_id,
                )
                .delete(synchronize_session=False)
            )
            session.commit()
            return int(deleted)


def default_store() -> WorkspaceStore:
    """The production store, resolved per call (the session factory is configured at startup)."""
    from database.connection import SessionLocal

    return WorkspaceStore(SessionLocal)


__all__ = ["MAX_PINS", "PinLimitReached", "PinView", "WorkspaceStore", "default_store"]
