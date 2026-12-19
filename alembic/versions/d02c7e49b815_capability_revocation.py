"""Add experimental capability revocation marker.

Revision ID: d02c7e49b815
Revises: c4b1d7a930ef
"""

from alembic import op
import sqlalchemy as sa

revision = "d02c7e49b815"  # pragma: allowlist secret - migration revision
down_revision = "c4b1d7a930ef"  # pragma: allowlist secret - migration revision
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("risk_decisions")}
    if "capability_revoked_at" not in existing:
        with op.batch_alter_table("risk_decisions") as batch:
            batch.add_column(sa.Column("capability_revoked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Discarding revocation state can resurrect an authorization after upgrade.
    # Refuse downgrade; rollback requires a controlled data migration and audit.
    raise RuntimeError("capability revocation state cannot safely be downgraded")
