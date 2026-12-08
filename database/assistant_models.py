"""Saved AI-assistant conversations (page audit 2026-12, C-01 / C-02).

A module of its own beside ``database/models.py`` and ``database/user_models.py``:
same ``Base``, same session factory, same database. The schema comes from
migrations ``c8h9a0t1c2v3``, ``7f896d29f196`` and ``g3n0w5p1n001``; ``scripts/schema_migration_check.py`` reads this file.
"""

from __future__ import annotations

from sqlalchemy import Column, DateTime, Index, Integer, String, Text, UniqueConstraint

from database.models import Base, PKBigInt, _utcnow


class AssistantConversation(Base):
    """One saved AI-assistant conversation, owned by exactly one authenticated subject.

    Conversations lived only in process memory (`api/chat.py::_agents`) and no
    route could read them back, so a navigation, reload, re-login or restart
    lost them (page audit C-01). `owner_sub` is the token's subject, never a
    request field; every read filters on it (`ai/assistant/conversations.py`).
    `client_session` is the label an older client sent as `session_id`, so a
    client that never learned conversation ids still maps to one conversation.
    """

    __tablename__ = "assistant_conversations"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    conversation_id = Column(String(40), unique=True, nullable=False, index=True)
    owner_sub = Column(String(64), nullable=False, index=True)
    #: trader | superadmin — decided server-side from the caller's role.
    profile = Column(String(24), nullable=False, default="trader")
    client_session = Column(String(128), nullable=True)
    title = Column(String(200), nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_assistant_conversation_owner", "owner_sub", "updated_at"),)


class AssistantMessage(Base):
    """One turn in a saved assistant conversation.

    An assistant row is written `pending` before the model is asked and
    finished when the turn ends — whether or not the client is still connected
    (page audit C-02) — so a client that left can fetch the answer later.
    `status`: pending | complete | partial | failed.
    """

    __tablename__ = "assistant_messages"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    message_id = Column(String(40), unique=True, nullable=False, index=True)
    conversation_id = Column(String(40), nullable=False, index=True)
    owner_sub = Column(String(64), nullable=False, index=True)
    #: user | assistant
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False, default="")
    status = Column(String(16), nullable=False, default="complete")
    #: model | offline | partial — who answered; NULL on a user row.
    mode = Column(String(16), nullable=True)
    provider = Column(String(64), nullable=True)
    model = Column(String(128), nullable=True)
    notice = Column(Text, nullable=True)
    tools_json = Column(Text, nullable=True)
    #: The component-experience event recorded for this reply; feedback
    #: (POST /api/chat/feedback) names it, so a restored reply can be rated.
    #: Migration ``7f896d29f196``.
    experience_event_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    __table_args__ = (Index("ix_assistant_thread", "conversation_id", "id"),)


class AssistantWorkspacePin(Base):
    """One card a user pinned from a saved assistant turn (ai/generative_ui/workspace.py).

    A reference, never a copy: (conversation, message, tool index). The card is
    rebuilt from the saved turn and re-validated on every read, so a pin can
    carry no figure the turn did not. ``owner_sub`` is the token's subject.
    """

    __tablename__ = "assistant_workspace_pins"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    pin_id = Column(String(40), unique=True, nullable=False, index=True)
    owner_sub = Column(String(64), nullable=False, index=True)
    conversation_id = Column(String(40), nullable=False, index=True)
    message_id = Column(String(40), nullable=False)
    tool_index = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("owner_sub", "message_id", "tool_index", name="uq_assistant_pin_owner_card"),
        Index("ix_assistant_pin_owner", "owner_sub", "id"),
    )


__all__ = ["AssistantConversation", "AssistantMessage", "AssistantWorkspacePin"]
