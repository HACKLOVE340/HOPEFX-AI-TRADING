"""unconfirmed_fill_traces — the unconfirmed-fill trace, visible on every host

A fill the venue executed but the ledger refused is traced to a JSONL file on
the local disk of the process that saw it (`finance.fill_posting`). Reconciliation
in another pod, or after the pod was replaced, read its own empty file and
reported nothing unresolved.

This table is the database copy of that trace. It is written best effort, in its
own session, after the JSONL line; the file stays the trace that survives a
database that cannot be written at all. Rows are never deleted: a later posting
sets `resolved_at`.

Quantity and price are stored as the exact text that was traced, not as floats.

Revision ID: u1f2t3r4a5c6
Revises: lz7a1b2c3d4e
Create Date: 2026-11-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "u1f2t3r4a5c6"  # pragma: allowlist secret - an alembic revision id
down_revision = "lz7a1b2c3d4e"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_TABLE = "unconfirmed_fill_traces"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    # A database built by `create_all()` already has the table (and its indexes):
    # this revision then has nothing to do.
    if _has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("trace_id", sa.String(32), nullable=False),
        sa.Column("account_id", sa.String(50), nullable=False),
        sa.Column("order_ref", sa.String(120), nullable=False, server_default=""),
        sa.Column("symbol", sa.String(32), nullable=True),
        sa.Column("side", sa.String(8), nullable=True),
        sa.Column("quantity", sa.String(40), nullable=True),
        sa.Column("price", sa.String(40), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.String(120), nullable=True),
        sa.Column("resolution_source", sa.String(200), nullable=True),
    )
    op.create_index("ix_unconfirmed_fill_traces_trace_id", _TABLE, ["trace_id"], unique=True)
    op.create_index("ix_unconfirmed_fill_traces_account_id", _TABLE, ["account_id"])


def downgrade() -> None:
    if not _has_table(_TABLE):
        return
    op.drop_index("ix_unconfirmed_fill_traces_account_id", table_name=_TABLE)
    op.drop_index("ix_unconfirmed_fill_traces_trace_id", table_name=_TABLE)
    op.drop_table(_TABLE)
