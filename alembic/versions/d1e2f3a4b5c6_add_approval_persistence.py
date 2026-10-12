"""Persist authorized-scan approvals and revocation state.

Revision ID: d1e2f3a4b5c6
Revises: b7c8d9e0f1a2
Create Date: 2026-10-11

The columns mirror ``security.authorized_scan.approvals`` records.  The
ordered check list is stored as JSON text so SQLite and PostgreSQL share one
contract.  Revocations are separate append-only rows so the approval decision
is not erased when its authority is withdrawn.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d1e2f3a4b5c6"
down_revision = "b7c8d9e0f1a2"
branch_labels = None
depends_on = None

_APPROVALS = "approval_records"
_REVOCATIONS = "approval_revocations"
_REVOCATION_UQ = "uq_approval_revocations_approval_id"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    """Create approval state only when it is not already present.

    The guard keeps this migration safe over a database first created by
    ``Base.metadata.create_all()``; deployment upgrades still build both
    tables from an empty database in chain order.
    """
    if not _has_table(_APPROVALS):
        op.create_table(
            _APPROVALS,
            sa.Column("approval_id", sa.String(length=36), nullable=False),
            sa.Column("host", sa.String(length=255), nullable=False),
            sa.Column("checks_json", sa.Text(), nullable=False),
            sa.Column("state", sa.String(length=20), nullable=False),
            sa.Column("requested_by", sa.String(length=128), nullable=False),
            sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("approved_by", sa.String(length=128), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("approval_note", sa.Text(), nullable=True),
            sa.Column("rejected_by", sa.String(length=128), nullable=True),
            sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("rejection_note", sa.Text(), nullable=True),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("used_by", sa.String(length=128), nullable=True),
            sa.Column("run_id", sa.String(length=128), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "state IN ('pending', 'approved', 'consumed', 'expired', 'rejected', 'revoked')",
                name="ck_approval_records_state",
            ),
            sa.PrimaryKeyConstraint("approval_id"),
        )
        op.create_index("ix_approval_records_host", _APPROVALS, ["host"])
        op.create_index("ix_approval_records_state", _APPROVALS, ["state"])
        op.create_index("ix_approval_records_requested_by", _APPROVALS, ["requested_by"])
        op.create_index("ix_approval_records_expires_at", _APPROVALS, ["expires_at"])
        op.create_index("ix_approval_records_run_id", _APPROVALS, ["run_id"])

    if not _has_table(_REVOCATIONS):
        op.create_table(
            _REVOCATIONS,
            sa.Column(
                "id",
                sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
                autoincrement=True,
                nullable=False,
            ),
            sa.Column("approval_id", sa.String(length=36), nullable=False),
            sa.Column("revoked_by", sa.String(length=128), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.ForeignKeyConstraint(
                ["approval_id"],
                [f"{_APPROVALS}.approval_id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("approval_id", name=_REVOCATION_UQ),
        )


def downgrade() -> None:
    """Remove revocation state and approval records in dependency order."""
    if _has_table(_REVOCATIONS):
        op.drop_table(_REVOCATIONS)
    if _has_table(_APPROVALS):
        for index in (
            "ix_approval_records_run_id",
            "ix_approval_records_expires_at",
            "ix_approval_records_requested_by",
            "ix_approval_records_state",
            "ix_approval_records_host",
        ):
            op.drop_index(index, table_name=_APPROVALS)
        op.drop_table(_APPROVALS)
