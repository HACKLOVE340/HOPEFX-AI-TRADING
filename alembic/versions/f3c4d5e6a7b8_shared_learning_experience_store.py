"""Tenant-scoped, append-only shared-learning manifests and events.

Revision ID: f3c4d5e6a7b8
Revises: e2f3a4b5c6d7
Create Date: 2026-10-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f3c4d5e6a7b8"
down_revision = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("training_dataset_manifests"):
        op.create_table(
            "training_dataset_manifests",
            sa.Column("manifest_id", sa.String(64), primary_key=True),
            sa.Column("tenant_id", sa.String(128), nullable=False),
            sa.Column("manifest_type", sa.String(40), nullable=False),
            sa.Column(
                "source_manifest_id",
                sa.String(64),
                sa.ForeignKey("training_dataset_manifests.manifest_id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("manifest_sha256", sa.String(64), nullable=False),
            sa.Column("manifest_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("length(manifest_id) = 64", name="ck_training_manifest_id_sha256_len"),
            sa.CheckConstraint("length(manifest_sha256) = 64", name="ck_training_manifest_sha256_len"),
        )
        op.create_index(
            "ix_training_manifest_tenant_type_created",
            "training_dataset_manifests",
            ["tenant_id", "manifest_type", "created_at"],
        )
    if not inspector.has_table("learning_experience_events"):
        op.create_table(
            "learning_experience_events",
            sa.Column("event_id", sa.String(36), primary_key=True),
            sa.Column("tenant_id", sa.String(128), nullable=False),
            sa.Column("idempotency_key", sa.String(255), nullable=False),
            sa.Column("event_type", sa.String(40), nullable=False),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("available_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decision_id", sa.String(128), nullable=True),
            sa.Column("parent_event_id", sa.String(36), nullable=True),
            sa.Column(
                "dataset_id",
                sa.String(64),
                sa.ForeignKey("training_dataset_manifests.manifest_id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("sample_id", sa.String(64), nullable=True),
            sa.Column("symbol", sa.String(40), nullable=True),
            sa.Column("timeframe", sa.String(20), nullable=True),
            sa.Column("model_sha256", sa.String(64), nullable=True),
            sa.Column("fold_id", sa.Integer(), nullable=True),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("payload_sha256", sa.String(64), nullable=False),
            sa.Column("event_sha256", sa.String(64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_learning_event_tenant_idempotency"),
            sa.CheckConstraint("length(event_id) = 36", name="ck_learning_event_id_uuid_len"),
            sa.CheckConstraint("length(payload_sha256) = 64", name="ck_learning_event_payload_sha256_len"),
            sa.CheckConstraint("length(event_sha256) = 64", name="ck_learning_event_sha256_len"),
        )
        op.create_index(
            "ix_learning_event_tenant_occurred",
            "learning_experience_events",
            ["tenant_id", "occurred_at"],
        )
        op.create_index(
            "ix_learning_event_tenant_dataset_time",
            "learning_experience_events",
            ["tenant_id", "dataset_id", "occurred_at"],
        )
        op.create_index(
            "ix_learning_event_tenant_decision",
            "learning_experience_events",
            ["tenant_id", "decision_id"],
        )


    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE training_dataset_manifests ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE training_dataset_manifests FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE learning_experience_events ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE learning_experience_events FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS tenant_training_manifests ON training_dataset_manifests")
        op.execute(
            "CREATE POLICY tenant_training_manifests ON training_dataset_manifests "
            "FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
        )
        op.execute("DROP POLICY IF EXISTS tenant_learning_events ON learning_experience_events")
        op.execute(
            "CREATE POLICY tenant_learning_events ON learning_experience_events "
            "FOR ALL USING (tenant_id = current_setting('app.current_tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
        )
        op.execute(
            "CREATE OR REPLACE FUNCTION hopefx_reject_learning_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'learning data is append-only'; END; $$"
        )
        op.execute("DROP TRIGGER IF EXISTS training_manifests_append_only ON training_dataset_manifests")
        op.execute(
            "CREATE TRIGGER training_manifests_append_only BEFORE UPDATE OR DELETE "
            "ON training_dataset_manifests FOR EACH ROW EXECUTE FUNCTION hopefx_reject_learning_mutation()"
        )
        op.execute("DROP TRIGGER IF EXISTS learning_events_append_only ON learning_experience_events")
        op.execute(
            "CREATE TRIGGER learning_events_append_only BEFORE UPDATE OR DELETE "
            "ON learning_experience_events FOR EACH ROW EXECUTE FUNCTION hopefx_reject_learning_mutation()"
        )
    elif bind.dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS training_manifests_append_only_update BEFORE UPDATE ON training_dataset_manifests "
            "BEGIN SELECT RAISE(ABORT, 'learning data is append-only'); END"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS training_manifests_append_only_delete BEFORE DELETE ON training_dataset_manifests "
            "BEGIN SELECT RAISE(ABORT, 'learning data is append-only'); END"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS learning_events_append_only_update BEFORE UPDATE ON learning_experience_events "
            "BEGIN SELECT RAISE(ABORT, 'learning data is append-only'); END"
        )
        op.execute(
            "CREATE TRIGGER IF NOT EXISTS learning_events_append_only_delete BEFORE DELETE ON learning_experience_events "
            "BEGIN SELECT RAISE(ABORT, 'learning data is append-only'); END"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS learning_events_append_only ON learning_experience_events")
        op.execute("DROP TRIGGER IF EXISTS training_manifests_append_only ON training_dataset_manifests")
        op.execute("DROP FUNCTION IF EXISTS hopefx_reject_learning_mutation()")
        op.execute("DROP POLICY IF EXISTS tenant_learning_events ON learning_experience_events")
        op.execute("DROP POLICY IF EXISTS tenant_training_manifests ON training_dataset_manifests")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS learning_events_append_only_update")
        op.execute("DROP TRIGGER IF EXISTS learning_events_append_only_delete")
        op.execute("DROP TRIGGER IF EXISTS training_manifests_append_only_update")
        op.execute("DROP TRIGGER IF EXISTS training_manifests_append_only_delete")
    op.drop_index("ix_learning_event_tenant_decision", table_name="learning_experience_events")
    op.drop_index("ix_learning_event_tenant_dataset_time", table_name="learning_experience_events")
    op.drop_index("ix_learning_event_tenant_occurred", table_name="learning_experience_events")
    op.drop_table("learning_experience_events")
    op.drop_index("ix_training_manifest_tenant_type_created", table_name="training_dataset_manifests")
    op.drop_table("training_dataset_manifests")
