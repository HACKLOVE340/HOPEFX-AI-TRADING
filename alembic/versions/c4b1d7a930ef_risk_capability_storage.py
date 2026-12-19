"""Add nullable storage for an experimental risk-decision capability.

Legacy records have no capability. No execution path is enabled by this schema.

Revision ID: c4b1d7a930ef
Revises: 84b09a0e15f5
"""

from alembic import op
import sqlalchemy as sa

revision = "c4b1d7a930ef"  # pragma: allowlist secret - migration revision
down_revision = "84b09a0e15f5"  # pragma: allowlist secret - migration revision
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("risk_decisions")}
    columns = (
        sa.Column("capability_digest", sa.String(length=64), nullable=True),
        sa.Column("capability_binding_digest", sa.String(length=64), nullable=True),
        sa.Column("capability_consumed_at", sa.DateTime(timezone=True), nullable=True),
    )
    missing = [column for column in columns if column.name not in existing]
    if missing:
        with op.batch_alter_table("risk_decisions") as batch:
            for column in missing:
                batch.add_column(column)


def downgrade() -> None:
    from database.capability_migration_guard import require_empty_capability_history

    require_empty_capability_history(
        op.get_bind(), ("capability_digest", "capability_binding_digest", "capability_consumed_at")
    )
    with op.batch_alter_table("risk_decisions") as batch:
        batch.drop_column("capability_consumed_at")
        batch.drop_column("capability_binding_digest")
        batch.drop_column("capability_digest")
