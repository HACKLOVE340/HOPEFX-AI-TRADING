"""Active shared-RL serving projection backed by append-only activation events.

Revision ID: 7e3a9c2f6b41
Revises: f3c4d5e6a7b8
Create Date: 2026-10-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "7e3a9c2f6b41"  # pragma: allowlist secret
down_revision = "f3c4d5e6a7b8"  # pragma: allowlist secret
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Idempotent over a create_all() database: the table may already exist there.
    # Same guard as the sibling migrations (see correction MIGRATE-OVER-CREATEALL).
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "shared_rl_serving_pointers" not in existing:
        _create_pointer_table()
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE shared_rl_serving_pointers ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE shared_rl_serving_pointers FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_shared_rl_serving_pointers ON shared_rl_serving_pointers")
        op.execute(
            "CREATE POLICY tenant_shared_rl_serving_pointers ON shared_rl_serving_pointers "
            "FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
        )


def _create_pointer_table() -> None:
    op.create_table(
        "shared_rl_serving_pointers",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("symbol", sa.String(40), primary_key=True),
        sa.Column("timeframe", sa.String(20), primary_key=True),
        sa.Column(
            "active_manifest_id",
            sa.String(64),
            sa.ForeignKey("training_dataset_manifests.manifest_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "activation_event_id",
            sa.String(36),
            sa.ForeignKey("learning_experience_events.event_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(symbol) <= 40", name="ck_shared_rl_pointer_symbol_len"),
        sa.CheckConstraint("length(timeframe) <= 20", name="ck_shared_rl_pointer_timeframe_len"),
        sa.CheckConstraint("revision >= 0", name="ck_shared_rl_pointer_revision_nonnegative"),
    )
    op.create_index(
        "ix_shared_rl_pointer_updated",
        "shared_rl_serving_pointers",
        ["tenant_id", "updated_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_shared_rl_serving_pointers ON shared_rl_serving_pointers")
    op.drop_index("ix_shared_rl_pointer_updated", table_name="shared_rl_serving_pointers")
    op.drop_table("shared_rl_serving_pointers")
