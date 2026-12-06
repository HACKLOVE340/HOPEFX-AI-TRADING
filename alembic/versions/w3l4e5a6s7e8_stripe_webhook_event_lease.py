"""stripe_webhook_events: a claim is a lease (state + lease_expires_at)

``record_stripe_event`` committed an event as processed BEFORE the caller applied
it. A worker killed between the commit and the purchase or subscription update left
the event "processed" forever, and Stripe's retry read "duplicate" and skipped the
paid action (Greptile P1 on PR 420). A row is now ``claimed`` with a lease until its
effect is applied, then ``done``; a claim whose lease expired is taken over, and a per-claim token stops a worker
whose lease expired from completing or deleting the new owner's claim.

Existing rows were written by code that recorded an event only as processed, so
they become ``done`` (the server default) with no lease.

Revision ID: w3l4e5a6s7e8
Revises: v2s3t4r5i6p7
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "w3l4e5a6s7e8"  # pragma: allowlist secret - an alembic revision id
down_revision = "v2s3t4r5i6p7"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_TABLE = "stripe_webhook_events"


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(_TABLE):
        return set()
    return {c["name"] for c in insp.get_columns(_TABLE)}


def upgrade() -> None:
    cols = _columns()
    if not cols:
        return
    with op.batch_alter_table(_TABLE) as batch:
        if "state" not in cols:
            batch.add_column(sa.Column("state", sa.String(16), nullable=False, server_default="done"))
        if "lease_expires_at" not in cols:
            batch.add_column(sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
        if "claim_token" not in cols:
            batch.add_column(sa.Column("claim_token", sa.String(36), nullable=True))


def downgrade() -> None:
    cols = _columns()
    with op.batch_alter_table(_TABLE) as batch:
        if "claim_token" in cols:
            batch.drop_column("claim_token")
        if "lease_expires_at" in cols:
            batch.drop_column("lease_expires_at")
        if "state" in cols:
            batch.drop_column("state")
