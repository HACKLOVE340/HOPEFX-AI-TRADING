"""Merge the community-storage and pinned-card-workspace migration histories.

Revision ID: m3rg3c0mp1n5
Revises: cm1a2b3c4d5e, g3n0w5p1n001
Create Date: 2026-12-13

Both were merged to main on 2026-12-08 on top of 7f896d29f196, leaving two
heads, so ``alembic upgrade head`` refused to run. No applied migration is
rewritten and this merge performs no schema or data mutation.
"""

from __future__ import annotations

revision = "m3rg3c0mp1n5"  # pragma: allowlist secret - an alembic revision id
down_revision = ("cm1a2b3c4d5e", "g3n0w5p1n001")  # pragma: allowlist secret - alembic revision IDs, not credentials
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Both parents already contain their schema changes."""


def downgrade() -> None:
    """Leave parent schemas intact when stepping off the merge revision."""
