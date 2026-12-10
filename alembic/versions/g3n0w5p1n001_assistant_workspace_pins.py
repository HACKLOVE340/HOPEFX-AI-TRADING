"""assistant_workspace_pins — cards a user pinned from saved assistant turns

A pin is a reference (conversation, message, tool index), never a copy of the
card's figures: ``ai/generative_ui/workspace.py`` rebuilds and re-validates
the card from the saved turn on every read. Owned by the token's subject.

Revision ID: g3n0w5p1n001
Revises: 7f896d29f196
Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "g3n0w5p1n001"  # pragma: allowlist secret - an alembic revision id
down_revision = "7f896d29f196"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_TABLE = "assistant_workspace_pins"


def upgrade() -> None:
    # Guarded: a database built by create_all() already has the table.
    if sa.inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("pin_id", sa.String(length=40), nullable=False),
        sa.Column("owner_sub", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", sa.String(length=40), nullable=False),
        sa.Column("message_id", sa.String(length=40), nullable=False),
        sa.Column("tool_index", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("owner_sub", "message_id", "tool_index", name="uq_assistant_pin_owner_card"),
    )
    op.create_index("ix_assistant_workspace_pins_pin_id", _TABLE, ["pin_id"], unique=True)
    op.create_index("ix_assistant_workspace_pins_owner_sub", _TABLE, ["owner_sub"])
    op.create_index("ix_assistant_workspace_pins_conversation_id", _TABLE, ["conversation_id"])
    op.create_index("ix_assistant_pin_owner", _TABLE, ["owner_sub", "id"])


def downgrade() -> None:
    op.drop_table(_TABLE)
