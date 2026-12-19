"""Reserve a single capability issuance per account and order.

Revision ID: e31f92a7c5b4
Revises: d02c7e49b815
"""

from alembic import op
import sqlalchemy as sa

revision = "e31f92a7c5b4"  # pragma: allowlist secret - migration revision
down_revision = "d02c7e49b815"  # pragma: allowlist secret - migration revision
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    cols = {col["name"] for col in inspector.get_columns("risk_decisions")}
    if "capability_order_key" not in cols:
        with op.batch_alter_table("risk_decisions") as batch:
            batch.add_column(sa.Column("capability_order_key", sa.String(length=64), nullable=True))
    inspector = sa.inspect(op.get_bind())
    indexes = inspector.get_indexes("risk_decisions")
    constraints = inspector.get_unique_constraints("risk_decisions")
    has_unique = any(item.get("column_names") == ["capability_order_key"] for item in constraints) or any(
        item.get("column_names") == ["capability_order_key"]
        and bool(item.get("unique"))
        and not item.get("dialect_options")
        for item in indexes
    )
    if not has_unique:
        op.create_index(
            "uq_risk_decisions_capability_order_key", "risk_decisions", ["capability_order_key"], unique=True
        )


def downgrade() -> None:
    raise RuntimeError("discarding capability order reservations can permit reissuance")
