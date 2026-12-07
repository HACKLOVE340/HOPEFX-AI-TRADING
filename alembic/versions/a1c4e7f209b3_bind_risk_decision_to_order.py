"""risk_decisions — record what the decision approved, not only that it approved

`risk_decisions` recorded `account_id` and an optional `order_id`. That is enough
to prove "risk said yes for this account"; it is not enough to prove the yes was
for **this** order.

Concretely, an approval issued for a 0.1-lot BUY of XAU_USD stayed valid for its
whole TTL and could be presented for a 10-lot SELL of EUR_USD on the same
account. The token attested that a decision had happened somewhere, which is not
the property an approval contract exists to provide. `RiskEnforcementService`
already evaluated symbol/side/quantity and wrote them into `inputs_json`, but
nothing could query them, so nothing ever compared them to the order in hand.

These three columns make the binding queryable, which is what lets
`ExecutionEngine` refuse an order whose decision was issued for something else.

Nullable on purpose: decisions recorded before this revision have no binding,
and a missing binding must not read as a match. Verification treats NULL as
"cannot confirm this order", never as "approves it".

Revision ID: a1c4e7f209b3
Revises: f6e5d4c3b2a1
Create Date: 2026-11-16
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a1c4e7f209b3"  # pragma: allowlist secret - an alembic revision id
down_revision = "f6e5d4c3b2a1"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A database built by `Base.metadata.create_all()` already has these columns
    # (the ORM model carries them), and adding them again fails with "duplicate
    # column". Add only what is missing, as the other create_all-tolerant
    # revisions here do. A missing `risk_decisions` table is NOT skipped: the
    # batch below still fails on it, because that would be a broken chain.
    inspector = sa.inspect(op.get_bind())
    existing = {c["name"] for c in inspector.get_columns("risk_decisions")}
    wanted = (
        sa.Column("symbol", sa.String(length=32), nullable=True),
        sa.Column("side", sa.String(length=10), nullable=True),
        sa.Column("quantity", sa.Float(), nullable=True),
    )
    missing = [column for column in wanted if column.name not in existing]
    if missing:
        with op.batch_alter_table("risk_decisions") as batch:
            for column in missing:
                batch.add_column(column)
    indexes = {ix["name"] for ix in inspector.get_indexes("risk_decisions")}
    if "ix_risk_decisions_symbol" not in indexes:
        op.create_index("ix_risk_decisions_symbol", "risk_decisions", ["symbol"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_risk_decisions_symbol", table_name="risk_decisions")
    with op.batch_alter_table("risk_decisions") as batch:
        batch.drop_column("quantity")
        batch.drop_column("side")
        batch.drop_column("symbol")
