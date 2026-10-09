"""Merge operator memory and tick timestamp migration histories.

Revision ID: cc8dd9ee0ff1
Revises: bb7cc8dd9ee0, f2a3b4c5d6e7
Create Date: 2026-10-06

Both parent histories must be applied before this revision. No applied
migration is rewritten and this merge performs no schema or data mutation.
"""

from __future__ import annotations

revision = "cc8dd9ee0ff1"
down_revision = ("bb7cc8dd9ee0", "f2a3b4c5d6e7")  # pragma: allowlist secret - alembic revision IDs, not credentials
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Both parents already contain their schema changes."""


def downgrade() -> None:
    """Leave parent schemas intact when stepping off the merge revision."""
