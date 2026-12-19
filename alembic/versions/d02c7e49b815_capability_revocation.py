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
    # Discarding any capability/revocation history can resurrect authority.
    # Only an empty history may be downgraded, under a database write lock.
    from database.capability_migration_guard import require_empty_capability_history

    require_empty_capability_history(
        op.get_bind(),
        ("capability_digest", "capability_binding_digest", "capability_consumed_at", "capability_revoked_at"),
    )
    with op.batch_alter_table("risk_decisions") as batch:
        batch.drop_column("capability_revoked_at")
