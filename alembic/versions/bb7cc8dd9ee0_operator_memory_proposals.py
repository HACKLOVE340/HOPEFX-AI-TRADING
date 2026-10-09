"""Persist pending long-term operator-memory proposals.

Revision ID: bb7cc8dd9ee0
Revises: aa6bb7cc8dd9
Create Date: 2026-10-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "bb7cc8dd9ee0"
down_revision = "aa6bb7cc8dd9"
branch_labels = None
depends_on = None

_MEMORY = "ai_operator_memory"
_PROPOSALS = "ai_operator_memory_proposals"


def _pk() -> sa.types.TypeEngine:
    return sa.BigInteger().with_variant(sa.Integer, "sqlite")


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table(_MEMORY):
        inspector = sa.inspect(op.get_bind())
        columns = {column["name"] for column in inspector.get_columns(_MEMORY)}
        if "proposal_id" not in columns:
            with op.batch_alter_table(_MEMORY) as batch:
                batch.add_column(sa.Column("proposal_id", sa.String(length=64), nullable=True))
                batch.create_unique_constraint(
                    "uq_ai_operator_memory_proposal_id",
                    ["proposal_id"],
                )
                batch.create_index(
                    "ix_ai_operator_memory_proposal_id",
                    ["proposal_id"],
                    unique=False,
                )

    if not _has_table(_PROPOSALS):
        op.create_table(
            _PROPOSALS,
            sa.Column("id", _pk(), primary_key=True, autoincrement=True),
            sa.Column("proposal_id", sa.String(length=64), nullable=False),
            sa.Column("operator", sa.String(length=128), nullable=False),
            sa.Column("proposal_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint(
                "proposal_id",
                name="uq_ai_operator_memory_proposals_proposal_id",
            ),
        )
        op.create_index(
            "ix_ai_operator_memory_proposals_proposal_id",
            _PROPOSALS,
            ["proposal_id"],
        )
        op.create_index(
            "ix_ai_operator_memory_proposals_operator",
            _PROPOSALS,
            ["operator"],
        )
        op.create_index(
            "ix_ai_operator_memory_proposals_created_at",
            _PROPOSALS,
            ["created_at"],
        )
        op.create_index(
            "ix_ai_operator_memory_proposal_owner",
            _PROPOSALS,
            ["operator", "created_at"],
        )


def downgrade() -> None:
    if _has_table(_PROPOSALS):
        op.drop_table(_PROPOSALS)

    if _has_table(_MEMORY):
        inspector = sa.inspect(op.get_bind())
        columns = {column["name"] for column in inspector.get_columns(_MEMORY)}
        if "proposal_id" in columns:
            with op.batch_alter_table(_MEMORY) as batch:
                batch.drop_index("ix_ai_operator_memory_proposal_id")
                batch.drop_constraint(
                    "uq_ai_operator_memory_proposal_id",
                    type_="unique",
                )
                batch.drop_column("proposal_id")
