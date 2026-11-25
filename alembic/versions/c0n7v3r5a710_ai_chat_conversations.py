"""ai_chat_conversations / ai_chat_turns — durable assistant conversations

`api/chat.py` held each conversation in process memory, so a restart lost it.
These two tables are the store behind `ai/assistant/transcripts.py`: one row
per (owner, label) conversation with a head pointer, and append-only turns
linked by parent id, which is what makes rewind and branch possible without
rewriting history. The owner is a column on both tables, so isolation is
enforced in SQL.

Revision ID: c0n7v3r5a710
Revises: u1f2t3r4a5c6
Create Date: 2026-11-25
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c0n7v3r5a710"  # pragma: allowlist secret - an alembic revision id
down_revision = "u1f2t3r4a5c6"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_CONVERSATIONS = "ai_chat_conversations"
_TURNS = "ai_chat_turns"


def _pk() -> sa.types.TypeEngine:
    return sa.BigInteger().with_variant(sa.Integer, "sqlite")


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    # A database built by `create_all()` already has the tables.
    if not _has_table(_CONVERSATIONS):
        op.create_table(
            _CONVERSATIONS,
            sa.Column("id", _pk(), primary_key=True, autoincrement=True),
            sa.Column("conversation_id", sa.String(length=64), nullable=False),
            sa.Column("owner", sa.String(length=128), nullable=False),
            sa.Column("label", sa.String(length=128), nullable=False),
            sa.Column("head_turn_id", sa.String(length=64), nullable=True),
            sa.Column("forked_from_conversation_id", sa.String(length=64), nullable=True),
            sa.Column("forked_from_turn_id", sa.String(length=64), nullable=True),
            sa.Column("turn_count", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("conversation_id", name="uq_ai_chat_conversations_conversation_id"),
            sa.UniqueConstraint("owner", "label", name="uq_ai_chat_conversations_owner_label"),
        )
        op.create_index("ix_ai_chat_conversations_conversation_id", _CONVERSATIONS, ["conversation_id"], unique=True)
        op.create_index("ix_ai_chat_conversations_owner", _CONVERSATIONS, ["owner"])
        op.create_index("ix_ai_chat_conversations_updated_at", _CONVERSATIONS, ["updated_at"])
        op.create_index("ix_ai_chat_conversations_owner_updated", _CONVERSATIONS, ["owner", "updated_at"])

    if not _has_table(_TURNS):
        op.create_table(
            _TURNS,
            sa.Column("id", _pk(), primary_key=True, autoincrement=True),
            sa.Column("turn_id", sa.String(length=64), nullable=False),
            sa.Column("owner", sa.String(length=128), nullable=False),
            sa.Column("conversation_id", sa.String(length=64), nullable=False),
            sa.Column("parent_turn_id", sa.String(length=64), nullable=True),
            sa.Column("role", sa.String(length=16), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("meta_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("turn_id", name="uq_ai_chat_turns_turn_id"),
        )
        op.create_index("ix_ai_chat_turns_turn_id", _TURNS, ["turn_id"], unique=True)
        op.create_index("ix_ai_chat_turns_owner", _TURNS, ["owner"])
        op.create_index("ix_ai_chat_turns_conversation_id", _TURNS, ["conversation_id"])
        op.create_index("ix_ai_chat_turns_owner_conversation", _TURNS, ["owner", "conversation_id"])


def downgrade() -> None:
    if _has_table(_TURNS):
        op.drop_table(_TURNS)
    if _has_table(_CONVERSATIONS):
        op.drop_table(_CONVERSATIONS)
