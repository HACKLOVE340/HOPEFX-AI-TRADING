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
    from database.capability_migration_guard import require_empty_capability_history

    conn = op.get_bind()
    require_empty_capability_history(
        conn,
        (
            "capability_digest",
            "capability_binding_digest",
            "capability_consumed_at",
            "capability_revoked_at",
            "capability_order_key",
        ),
    )
    inspector = sa.inspect(conn)
    indexes = inspector.get_indexes("risk_decisions")
    constraints = inspector.get_unique_constraints("risk_decisions")
    name = "uq_risk_decisions_capability_order_key"
    if not any(item.get("name") == name and item.get("column_names") == ["capability_order_key"] for item in indexes):
        raise RuntimeError("capability reservation index layout cannot safely be downgraded")
    if any(
        "capability_order_key" in (item.get("column_names") or []) and item.get("name") != name for item in indexes
    ) or any("capability_order_key" in (item.get("column_names") or []) for item in constraints):
        raise RuntimeError("capability reservation constraint layout cannot safely be downgraded")
    op.drop_index(name, table_name="risk_decisions")
    with op.batch_alter_table("risk_decisions") as batch:
        batch.drop_column("capability_order_key")
