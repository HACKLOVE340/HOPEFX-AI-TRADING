"""durable shared calibration observations

Revision ID: b7c8d9e0f1a2
Revises: c9d0e1f2a3b4
Create Date: 2026-10-10
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7c8d9e0f1a2"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None

_TABLE = "calibration_observations"


def upgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("agent", sa.String(length=100), nullable=False),
        sa.Column("prediction_key", sa.String(length=200), nullable=False),
        sa.Column("stated", sa.Float(), nullable=False),
        sa.Column("predicted_at", sa.DateTime(), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("agent", "prediction_key", name="uq_calibration_agent_key"),
    )
    op.create_index("ix_calibration_observations_agent", _TABLE, ["agent"])
    op.create_index("ix_calibration_observations_predicted_at", _TABLE, ["predicted_at"])


def downgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(_TABLE):
        return
    op.drop_index("ix_calibration_observations_predicted_at", table_name=_TABLE)
    op.drop_index("ix_calibration_observations_agent", table_name=_TABLE)
    op.drop_table(_TABLE)
