"""totp_used_steps: a spent TOTP step is shared by every API worker

``auth.totp_replay`` kept its (user, step) ledger in process memory, so with N
workers one code could be accepted N times (Greptile P2 on PR 420). The primary key
now makes the database the guard.

Revision ID: a7t8o9t0p1s2
Revises: w3l4e5a6s7e8
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7t8o9t0p1s2"  # pragma: allowlist secret - an alembic revision id
down_revision = "w3l4e5a6s7e8"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_TABLE = "totp_used_steps"


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("step", sa.BigInteger, nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "step", name="pk_totp_used_steps"),
    )


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table(_TABLE):
        op.drop_table(_TABLE)
