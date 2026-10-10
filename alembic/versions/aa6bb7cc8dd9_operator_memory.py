"""Add durable operator-scoped AI memory.

Working memory intentionally remains process-local. Session, episodic, project
and approved long-term entries need to survive application restarts without
sharing state across operators.

Revision ID: aa6bb7cc8dd9
Revises: z5a6b7c8d9e0
Create Date: 2026-10-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "aa6bb7cc8dd9"
down_revision = "z5a6b7c8d9e0"
branch_labels = None
depends_on = None

_TABLE = "ai_operator_memory"


def _pk() -> sa.types.TypeEngine:
    return sa.BigInteger().with_variant(sa.Integer, "sqlite")


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table(_TABLE):
        return

    op.create_table(
        _TABLE,
        sa.Column("id", _pk(), primary_key=True, autoincrement=True),
        sa.Column("entry_id", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=128), nullable=False),
        sa.Column("tier", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=192), nullable=True),
        sa.Column("entry_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("entry_id", name="uq_ai_operator_memory_entry_id"),
    )
    op.create_index("ix_ai_operator_memory_entry_id", _TABLE, ["entry_id"])
    op.create_index("ix_ai_operator_memory_operator", _TABLE, ["operator"])
    op.create_index("ix_ai_operator_memory_tier", _TABLE, ["tier"])
    op.create_index("ix_ai_operator_memory_kind", _TABLE, ["kind"])
    op.create_index("ix_ai_operator_memory_session_id", _TABLE, ["session_id"])
    op.create_index(
        "ix_ai_operator_memory_scope",
        _TABLE,
        ["operator", "tier", "created_at"],
    )
    op.create_index(
        "ix_ai_operator_memory_session",
        _TABLE,
        ["operator", "session_id"],
    )


def downgrade() -> None:
    if _has_table(_TABLE):
        op.drop_table(_TABLE)
