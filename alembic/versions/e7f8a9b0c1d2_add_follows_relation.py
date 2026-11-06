"""Add the follows relation table.

Revision ID: e7f8a9b0c1d2
Revises: d1e2f3a4b5c6
Create Date: 2026-10-13

`POST /api/profiles/{trader_id}/follow` used to increment two integers on an
in-memory profile record: following a non-existent trader succeeded and moved
the caller's counter, a second follow counted twice, and the follower list was
always empty while its count was not (audit F-42). A follow is now a row in
`follows`, and every counter the API reports is a count over that table.

The unique constraint on (follower_id, followee_id) is what makes a repeated
follow idempotent — the API treats the resulting integrity error as "already
following" rather than as a failure.

Idempotent, like the migrations before it: a database first created by
``Base.metadata.create_all()`` (development and test) already has the table, and
the guard leaves it alone.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e7f8a9b0c1d2"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None

_TABLE = "follows"
_UQ_PAIR = "uq_follows_pair"
_IX_FOLLOWER = "ix_follows_follower_id"
_IX_FOLLOWEE = "ix_follows_followee_id"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_index(name: str, table: str) -> bool:
    try:
        indexes = sa.inspect(op.get_bind()).get_indexes(table)
    except Exception:  # noqa: BLE001 — an unreadable table is handled by the create path
        return False
    return any(index.get("name") == name for index in indexes)


def upgrade() -> None:
    """Create the relation table when it is not already present."""
    if not _has_table(_TABLE):
        op.create_table(
            _TABLE,
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("follower_id", sa.String(length=36), nullable=False),
            sa.Column("followee_id", sa.String(length=36), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("follower_id", "followee_id", name=_UQ_PAIR),
        )
    for name, column in ((_IX_FOLLOWER, "follower_id"), (_IX_FOLLOWEE, "followee_id")):
        if not _has_index(name, _TABLE):
            op.create_index(name, _TABLE, [column])


def downgrade() -> None:
    """Drop the relation table and its indexes."""
    if not _has_table(_TABLE):
        return
    for name in (_IX_FOLLOWEE, _IX_FOLLOWER):
        if _has_index(name, _TABLE):
            op.drop_index(name, table_name=_TABLE)
    op.drop_table(_TABLE)
