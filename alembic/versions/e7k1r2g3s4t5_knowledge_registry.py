"""knowledge registry — durable sources, assets, transitions and flag audit

AI domains 28/43. `ai/knowledge/` was in-memory only, so a source's purpose
flags, an asset's lifecycle state and its audit trail evaporated on restart,
and a permission change left no record of who made it or why.

* `knowledge_assets.sha256` is UNIQUE: dedup is enforced by the database,
  because a read-then-insert check in Python races.
* `knowledge_asset_transitions` and `knowledge_source_flag_changes` are
  append-only audit tables (the application never updates or deletes them).
* Every timestamp is timezone-aware.

Revision ID: e7k1r2g3s4t5
Revises: 899349bf8023
Create Date: 2026-11-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e7k1r2g3s4t5"
down_revision = "899349bf8023"
branch_labels = None
depends_on = None

_SOURCES = "knowledge_sources"
_ASSETS = "knowledge_assets"
_TRANSITIONS = "knowledge_asset_transitions"
_FLAGS = "knowledge_source_flag_changes"

_PK = sa.BigInteger().with_variant(sa.Integer, "sqlite")
_TS = sa.DateTime(timezone=True)


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table(_SOURCES):
        op.create_table(
            _SOURCES,
            sa.Column("id", sa.String(128), primary_key=True),
            sa.Column("provider", sa.String(256), nullable=False),
            sa.Column("canonical_url", sa.Text(), nullable=False),
            sa.Column("source_type", sa.String(32), nullable=False),
            sa.Column("owner", sa.String(128), nullable=False),
            sa.Column("terms_url", sa.Text(), nullable=False),
            sa.Column("licence", sa.String(256), nullable=False),
            sa.Column("trust_status", sa.String(16), nullable=False),
            sa.Column("retrieval_allowed", sa.Boolean(), nullable=False),
            sa.Column("training_allowed", sa.Boolean(), nullable=False),
            sa.Column("commercial_use_allowed", sa.Boolean(), nullable=False),
            sa.Column("redistribution_allowed", sa.Boolean(), nullable=False),
            sa.Column("personal_data_present", sa.Boolean(), nullable=False),
            sa.Column("attribution_required", sa.Boolean(), nullable=False),
            sa.Column("licence_review_status", sa.String(16), nullable=False),
            sa.Column("retention_days", sa.Integer(), nullable=True),
            sa.Column("created_at", _TS, nullable=False),
        )
    if not _has_table(_ASSETS):
        op.create_table(
            _ASSETS,
            sa.Column("id", sa.String(128), primary_key=True),
            sa.Column(
                "source_id", sa.String(128), sa.ForeignKey(f"{_SOURCES}.id", ondelete="RESTRICT"), nullable=False
            ),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("state", sa.String(16), nullable=False),
            sa.Column("event_time", _TS, nullable=True),
            sa.Column("published_time", _TS, nullable=True),
            sa.Column("ingested_time", _TS, nullable=False),
            sa.Column("available_time", _TS, nullable=False),
            sa.Column("revision_time", _TS, nullable=True),
            sa.UniqueConstraint("sha256", name="uq_knowledge_assets_sha256"),
        )
        op.create_index(f"ix_{_ASSETS}_source_id", _ASSETS, ["source_id"])
    if not _has_table(_TRANSITIONS):
        op.create_table(
            _TRANSITIONS,
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("asset_id", sa.String(128), sa.ForeignKey(f"{_ASSETS}.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("from_state", sa.String(16), nullable=False),
            sa.Column("to_state", sa.String(16), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("actor", sa.String(128), nullable=False),
            sa.Column("at", _TS, nullable=False),
        )
        op.create_index(f"ix_{_TRANSITIONS}_asset_id", _TRANSITIONS, ["asset_id"])
    if not _has_table(_FLAGS):
        op.create_table(
            _FLAGS,
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column(
                "source_id", sa.String(128), sa.ForeignKey(f"{_SOURCES}.id", ondelete="RESTRICT"), nullable=False
            ),
            sa.Column("field", sa.String(64), nullable=False),
            sa.Column("old_value", sa.String(64), nullable=False),
            sa.Column("new_value", sa.String(64), nullable=False),
            sa.Column("actor", sa.String(128), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("at", _TS, nullable=False),
        )
        op.create_index(f"ix_{_FLAGS}_source_id", _FLAGS, ["source_id"])


def downgrade() -> None:
    for table in (_FLAGS, _TRANSITIONS, _ASSETS, _SOURCES):
        if _has_table(table):
            op.drop_table(table)
