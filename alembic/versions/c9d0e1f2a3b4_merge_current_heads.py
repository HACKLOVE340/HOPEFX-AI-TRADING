"""merge the existing schema heads before calibration observations

Revision ID: c9d0e1f2a3b4
Revises: cc8dd9ee0ff1, a6b7c8d9e0f1
Create Date: 2026-10-10
"""
from __future__ import annotations

revision = "c9d0e1f2a3b4"
down_revision = ("cc8dd9ee0ff1", "a6b7c8d9e0f1")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Both parent histories already contain their schema changes."""


def downgrade() -> None:
    """Leave both parent schemas intact when stepping off the merge."""
