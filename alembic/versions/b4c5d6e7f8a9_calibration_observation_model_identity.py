"""Attribute each calibration observation to the model that made it.

Revision ID: b4c5d6e7f8a9
Revises: 7e3a9c2f6b41
Create Date: 2026-11-04

`calibration_observations` recorded that an agent claimed a confidence and stored
nothing about what the claim was about, so a reading pooled every model's
predictions into one rate. `ai/core/calibration.record` now accepts a
`model_version` and a `feature_hash`, and this adds the columns they land in.

Both are nullable with no server default. A row written before this migration is
*unattributed*, and that is the honest stored state: back-filling a placeholder
would make an unknown model compare equal to every other unknown one.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b4c5d6e7f8a9"  # pragma: allowlist secret
down_revision = "7e3a9c2f6b41"  # pragma: allowlist secret
branch_labels = None
depends_on = None

_TABLE = "calibration_observations"


def _existing_columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if _TABLE not in set(inspector.get_table_names()):
        return set()
    return {column["name"] for column in inspector.get_columns(_TABLE)}


def upgrade() -> None:
    # Idempotent over a create_all() database: the ORM already declares these
    # columns, so on a database built from the models this is a no-op. Same guard
    # as the sibling migrations (see correction MIGRATE-OVER-CREATEALL).
    existing = _existing_columns()
    if not existing:
        return
    if "model_version" not in existing:
        op.add_column(_TABLE, sa.Column("model_version", sa.String(120), nullable=True))
    if "feature_hash" not in existing:
        op.add_column(_TABLE, sa.Column("feature_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    existing = _existing_columns()
    if "feature_hash" in existing:
        with op.batch_alter_table(_TABLE) as batch:
            batch.drop_column("feature_hash")
    if "model_version" in existing:
        with op.batch_alter_table(_TABLE) as batch:
            batch.drop_column("model_version")
