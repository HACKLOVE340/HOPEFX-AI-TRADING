"""assistant_conversations / assistant_messages — the assistant forgot every conversation

Chat history lived only in process memory and no route could read it back, so a
navigation, reload, re-login or restart lost the conversation (page audit C-01),
and a reply finished after the client left was thrown away (C-02).

Revision ID: c8h9a0t1c2v3
Revises: a7t8o9t0p1s2
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c8h9a0t1c2v3"  # pragma: allowlist secret - an alembic revision id
down_revision = "a7t8o9t0p1s2"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_CONV = "assistant_conversations"
_MSG = "assistant_messages"


def _has_table(name: str) -> bool:
    bind = op.get_bind()
    return sa.inspect(bind).has_table(name)


def _pk() -> sa.types.TypeEngine:
    return sa.BigInteger().with_variant(sa.Integer, "sqlite")


def upgrade() -> None:
    if not _has_table(_CONV):
        op.create_table(
            _CONV,
            sa.Column("id", _pk(), primary_key=True, autoincrement=True),
            sa.Column("conversation_id", sa.String(length=40), nullable=False, unique=True),
            sa.Column("owner_sub", sa.String(length=64), nullable=False),
            sa.Column("profile", sa.String(length=24), nullable=False, server_default="trader"),
            sa.Column("client_session", sa.String(length=128), nullable=True),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index(f"ix_{_CONV}_conversation_id", _CONV, ["conversation_id"], unique=True)
        op.create_index(f"ix_{_CONV}_owner_sub", _CONV, ["owner_sub"])
        op.create_index(f"ix_{_CONV}_updated_at", _CONV, ["updated_at"])
        op.create_index("ix_assistant_conversation_owner", _CONV, ["owner_sub", "updated_at"])
    if not _has_table(_MSG):
        op.create_table(
            _MSG,
            sa.Column("id", _pk(), primary_key=True, autoincrement=True),
            sa.Column("message_id", sa.String(length=40), nullable=False, unique=True),
            sa.Column("conversation_id", sa.String(length=40), nullable=False),
            sa.Column("owner_sub", sa.String(length=64), nullable=False),
            sa.Column("role", sa.String(length=16), nullable=False),
            sa.Column("content", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="complete"),
            sa.Column("mode", sa.String(length=16), nullable=True),
            sa.Column("provider", sa.String(length=64), nullable=True),
            sa.Column("model", sa.String(length=128), nullable=True),
            sa.Column("notice", sa.Text(), nullable=True),
            sa.Column("tools_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        op.create_index(f"ix_{_MSG}_message_id", _MSG, ["message_id"], unique=True)
        op.create_index(f"ix_{_MSG}_conversation_id", _MSG, ["conversation_id"])
        op.create_index(f"ix_{_MSG}_owner_sub", _MSG, ["owner_sub"])
        op.create_index("ix_assistant_thread", _MSG, ["conversation_id", "id"])


def downgrade() -> None:
    for table in (_MSG, _CONV):
        if _has_table(table):
            op.drop_table(table)
