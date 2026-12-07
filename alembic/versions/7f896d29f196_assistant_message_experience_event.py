"""assistant_messages.experience_event_id — a restored reply can be rated

Feedback on an assistant reply names the reply's component-experience event
(``POST /api/chat/feedback``). The saved-message API did not carry it, so a
reply read back from the server — after a reload, or on another device — had
no feedback controls (review of pull request 433).

Additive and nullable: existing rows keep NULL (no event recorded with them).

Revision ID: 7f896d29f196
Revises: c8h9a0t1c2v3
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "7f896d29f196"  # pragma: allowlist secret - an alembic revision id
down_revision = "c8h9a0t1c2v3"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_MSG = "assistant_messages"
_COL = "experience_event_id"


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def upgrade() -> None:
    # Guarded: a database built by create_all() already has the column.
    if not _has_column(_MSG, _COL):
        op.add_column(_MSG, sa.Column(_COL, sa.String(length=64), nullable=True))


def downgrade() -> None:
    if _has_column(_MSG, _COL):
        with op.batch_alter_table(_MSG) as batch:
            batch.drop_column(_COL)
