"""Saved assistant conversations: durable, per authenticated subject.

Before this, the only record of a chat was ``api/chat.py::_agents`` — process
memory, evicted at 500 conversations, lost on restart — and no route could read
it back (page audit C-01). A reply that finished after the client left was
thrown away (C-02).

Rules this store keeps:

* **Ownership is the token's subject.** Every read and write takes ``owner``
  and filters on it; a conversation id belonging to someone else reads exactly
  like one that does not exist (``None`` / ``False``), so its existence is not
  disclosed.
* **The assistant row exists before the model is asked** (``status=pending``)
  and is finished by the task that runs the turn, not by the HTTP response —
  so a client that disconnected can fetch the answer later.
* **What answered is stored with the answer** (mode, provider, model, notice):
  a saved retrieval answer still says it was not a language model.

Synchronous on an injected session factory, like ``support.tickets``; callers
on the event loop use ``asyncio.to_thread``.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

#: Longest title kept; the first user message is cut to this.
TITLE_CHARS = 80
#: Messages one fetch returns at most, newest kept.
MAX_MESSAGES = 500
#: Exchanges replayed into a fresh agent when a conversation is resumed.
RESUME_EXCHANGES = 20

PROFILES = ("trader", "superadmin")


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat() if value is not None else None


def profile_for_role(role: str | None) -> str:
    """The chat profile a role gets. Decided here, never by the client."""
    return "superadmin" if (role or "").strip().lower() == "superadmin" else "trader"


def _title(text: str) -> str:
    line = " ".join((text or "").split())
    if not line:
        return "New conversation"
    return line if len(line) <= TITLE_CHARS else line[: TITLE_CHARS - 1].rstrip() + "…"


@dataclass(frozen=True)
class ConversationView:
    conversation_id: str
    title: str
    profile: str
    created_at: str | None
    updated_at: str | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MessageView:
    message_id: str
    role: str
    content: str
    status: str
    mode: str | None
    provider: str | None
    model: str | None
    notice: str | None
    tools: list[dict[str, Any]]
    created_at: str | None
    completed_at: str | None
    #: Feedback names this; None on user rows and replies with no event.
    experience_event_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _conv_view(row: Any) -> ConversationView:
    return ConversationView(
        conversation_id=row.conversation_id,
        title=row.title,
        profile=row.profile,
        created_at=_iso(row.created_at),
        updated_at=_iso(row.updated_at),
    )


def _with_cards(tools: Any, read_at: str | None) -> list[Any]:
    """Saved tool outcomes with their cards re-validated (a saved card is never trusted
    as-is) and built for turns saved before cards existed, dated when the turn ran."""
    if not isinstance(tools, list):
        return []
    try:
        from ai.generative_ui.validator import attach

        return attach(tools, read_at=read_at)
    except Exception:  # a card is optional; the saved turn is not
        return tools


def _msg_view(row: Any) -> MessageView:
    try:
        tools = json.loads(row.tools_json) if row.tools_json else []
    except ValueError:
        tools = []
    return MessageView(
        message_id=row.message_id,
        role=row.role,
        content=row.content or "",
        status=row.status,
        mode=row.mode,
        provider=row.provider,
        model=row.model,
        notice=row.notice,
        tools=_with_cards(tools, _iso(row.completed_at)),
        created_at=_iso(row.created_at),
        completed_at=_iso(row.completed_at),
        experience_event_id=getattr(row, "experience_event_id", None),
    )


class ConversationStore:
    """Persistence for assistant conversations over an injected session factory."""

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    # ── conversations ────────────────────────────────────────────────────────

    def _owned(self, session: Any, owner: str, conversation_id: str) -> Any:
        from database.assistant_models import AssistantConversation

        return (
            session.query(AssistantConversation)
            .filter(
                AssistantConversation.conversation_id == conversation_id,
                AssistantConversation.owner_sub == owner,
            )
            .one_or_none()
        )

    def create(
        self, *, owner: str, profile: str, title: str = "", client_session: str | None = None
    ) -> ConversationView:
        from database.assistant_models import AssistantConversation

        if profile not in PROFILES:
            raise ValueError(f"unknown chat profile {profile!r}")
        now = _now()
        row = AssistantConversation(
            conversation_id=uuid.uuid4().hex,
            owner_sub=owner,
            profile=profile,
            client_session=client_session,
            title=_title(title),
            created_at=now,
            updated_at=now,
        )
        with self._session_factory() as session:
            session.add(row)
            session.commit()
            return _conv_view(row)

    def get(self, owner: str, conversation_id: str) -> ConversationView | None:
        with self._session_factory() as session:
            row = self._owned(session, owner, conversation_id)
            return _conv_view(row) if row is not None else None

    def for_client_session(self, *, owner: str, profile: str, client_session: str, title: str = "") -> ConversationView:
        """The one conversation an older client's ``session_id`` label maps to."""
        from database.assistant_models import AssistantConversation

        with self._session_factory() as session:
            row = (
                session.query(AssistantConversation)
                .filter(
                    AssistantConversation.owner_sub == owner,
                    AssistantConversation.client_session == client_session,
                )
                .order_by(AssistantConversation.id.desc())
                .first()
            )
            if row is not None:
                return _conv_view(row)
        return self.create(owner=owner, profile=profile, title=title, client_session=client_session)

    def list_for(self, owner: str, *, limit: int = 100) -> list[ConversationView]:
        from database.assistant_models import AssistantConversation

        with self._session_factory() as session:
            rows = (
                session.query(AssistantConversation)
                .filter(AssistantConversation.owner_sub == owner)
                .order_by(AssistantConversation.updated_at.desc(), AssistantConversation.id.desc())
                .limit(max(1, min(limit, 500)))
                .all()
            )
            return [_conv_view(r) for r in rows]

    def rename(self, owner: str, conversation_id: str, title: str) -> ConversationView | None:
        with self._session_factory() as session:
            row = self._owned(session, owner, conversation_id)
            if row is None:
                return None
            row.title = _title(title)
            row.updated_at = _now()
            session.commit()
            return _conv_view(row)

    def delete(self, owner: str, conversation_id: str) -> bool:
        from database.assistant_models import AssistantMessage

        with self._session_factory() as session:
            row = self._owned(session, owner, conversation_id)
            if row is None:
                return False
            session.query(AssistantMessage).filter(
                AssistantMessage.conversation_id == conversation_id,
                AssistantMessage.owner_sub == owner,
            ).delete(synchronize_session=False)
            session.delete(row)
            session.commit()
            return True

    # ── messages ─────────────────────────────────────────────────────────────

    def messages(self, owner: str, conversation_id: str, *, limit: int = MAX_MESSAGES) -> list[MessageView] | None:
        """The conversation's messages, oldest first; None when not this owner's."""
        from database.assistant_models import AssistantMessage

        with self._session_factory() as session:
            if self._owned(session, owner, conversation_id) is None:
                return None
            rows = (
                session.query(AssistantMessage)
                .filter(
                    AssistantMessage.conversation_id == conversation_id,
                    AssistantMessage.owner_sub == owner,
                )
                .order_by(AssistantMessage.id.desc())
                .limit(max(1, min(limit, MAX_MESSAGES)))
                .all()
            )
            return [_msg_view(r) for r in reversed(rows)]

    def start_turn(self, owner: str, conversation_id: str, user_text: str) -> tuple[str, str] | None:
        """Record the user's message and a pending assistant row; (user_id, reply_id)."""
        from database.assistant_models import AssistantMessage

        now = _now()
        with self._session_factory() as session:
            conv = self._owned(session, owner, conversation_id)
            if conv is None:
                return None
            user_row = AssistantMessage(
                message_id=uuid.uuid4().hex,
                conversation_id=conversation_id,
                owner_sub=owner,
                role="user",
                content=user_text,
                status="complete",
                created_at=now,
                completed_at=now,
            )
            reply_row = AssistantMessage(
                message_id=uuid.uuid4().hex,
                conversation_id=conversation_id,
                owner_sub=owner,
                role="assistant",
                content="",
                status="pending",
                created_at=now,
            )
            # A conversation created without a title (New conversation, Clear)
            # is named by its first prompt, as one opened by a first turn is.
            if conv.title == _title("") and not self._has_messages(session, owner, conversation_id):
                conv.title = _title(user_text)
            session.add(user_row)
            session.add(reply_row)
            conv.updated_at = now
            session.commit()
            return user_row.message_id, reply_row.message_id

    @staticmethod
    def _has_messages(session: Any, owner: str, conversation_id: str) -> bool:
        from database.assistant_models import AssistantMessage

        return (
            session.query(AssistantMessage.id)
            .filter(
                AssistantMessage.conversation_id == conversation_id,
                AssistantMessage.owner_sub == owner,
            )
            .first()
            is not None
        )

    def attach_experience_event(self, owner: str, message_id: str, event_id: str) -> bool:
        """Record the experience event of a finished reply, once.

        The event is recorded after the reply is finished (the stream route
        records it while sending the ``done`` frame), so it is attached here
        rather than passed to ``finish_reply``. False for a pending reply,
        another owner's, or one that already has an event.
        """
        from database.assistant_models import AssistantMessage

        if not event_id:
            return False
        with self._session_factory() as session:
            row = (
                session.query(AssistantMessage)
                .filter(
                    AssistantMessage.message_id == message_id,
                    AssistantMessage.owner_sub == owner,
                    AssistantMessage.role == "assistant",
                )
                .one_or_none()
            )
            if row is None or row.status == "pending" or row.experience_event_id:
                return False
            row.experience_event_id = str(event_id)[:64]
            session.commit()
            return True

    def finish_reply(
        self,
        owner: str,
        message_id: str,
        *,
        text: str,
        status: str,
        mode: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        notice: str | None = None,
        tools: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    ) -> bool:
        """Finish a pending reply. A finished reply is never overwritten."""
        from database.assistant_models import AssistantMessage

        if status not in ("complete", "partial", "failed"):
            raise ValueError(f"unknown reply status {status!r}")
        with self._session_factory() as session:
            row = (
                session.query(AssistantMessage)
                .filter(
                    AssistantMessage.message_id == message_id,
                    AssistantMessage.owner_sub == owner,
                    AssistantMessage.role == "assistant",
                )
                .one_or_none()
            )
            if row is None or row.status != "pending":
                return False
            row.content = text or ""
            row.status = status
            row.mode = mode
            row.provider = provider
            row.model = model
            row.notice = notice
            row.tools_json = json.dumps(list(tools), default=str) if tools else None
            row.completed_at = _now()
            session.commit()
            return True

    def exchanges(self, owner: str, conversation_id: str, *, limit: int = RESUME_EXCHANGES) -> list[tuple[str, str]]:
        """Finished (question, answer) pairs, oldest first — what a resumed agent is told."""
        msgs = self.messages(owner, conversation_id) or []
        pairs: list[tuple[str, str]] = []
        pending_q: str | None = None
        for m in msgs:
            if m.role == "user":
                pending_q = m.content
            elif m.role == "assistant" and pending_q is not None:
                if m.status == "complete" and m.content:
                    pairs.append((pending_q, m.content))
                pending_q = None
        return pairs[-limit:]


def default_store() -> ConversationStore:
    """The production store, resolved per call (the session factory is configured at startup)."""
    from database.connection import SessionLocal

    return ConversationStore(SessionLocal)


__all__ = [
    "MAX_MESSAGES",
    "PROFILES",
    "RESUME_EXCHANGES",
    "ConversationStore",
    "ConversationView",
    "MessageView",
    "default_store",
    "profile_for_role",
]
