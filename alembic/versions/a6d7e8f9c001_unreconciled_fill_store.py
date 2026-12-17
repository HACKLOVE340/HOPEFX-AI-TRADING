"""Persist unknown-price fill recovery records.

Revision ID: a6d7e8f9c001
Revises: 84b09a0e15f5
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a6d7e8f9c001"
down_revision: Union[str, Sequence[str], None] = "84b09a0e15f5"  # pragma: allowlist secret - alembic revision id
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `create_all()` is still used by some deployments before Alembic is
    # enabled. Make this migration safe over that already-created schema.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("unreconciled_fills"):
        existing_indexes = {index["name"] for index in inspector.get_indexes("unreconciled_fills")}
        if "ix_unreconciled_fill_symbol_resolution" not in existing_indexes:
            op.create_index(
                "ix_unreconciled_fill_symbol_resolution",
                "unreconciled_fills",
                ["symbol_canonical", "resolved_at"],
            )
        return

    op.create_table(
        "unreconciled_fills",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.String(50), nullable=False),
        sa.Column("order_ref", sa.String(120), nullable=False),
        sa.Column("symbol_raw", sa.String(32), nullable=False),
        sa.Column("symbol_canonical", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("quantity", sa.String(40), nullable=False),
        sa.Column("commission", sa.String(40)),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_by", sa.String(120)),
        sa.Column("resolution_source", sa.String(200)),
        sa.UniqueConstraint("account_id", "order_ref", name="uq_unreconciled_fill_account_order"),
    )
    op.create_index(
        "ix_unreconciled_fill_symbol_resolution",
        "unreconciled_fills",
        ["symbol_canonical", "resolved_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_unreconciled_fill_symbol_resolution", table_name="unreconciled_fills")
    op.drop_table("unreconciled_fills")
