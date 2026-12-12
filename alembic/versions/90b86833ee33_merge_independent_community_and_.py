"""merge independent community and assistant pin heads

Revision ID: 90b86833ee33
Revises: cm1a2b3c4d5e, g3n0w5p1n001
Create Date: 2026-12-11 18:57:33.368843
"""
from typing import Sequence, Union

revision: str = '90b86833ee33'
down_revision: Union[str, Sequence[str], None] = ('cm1a2b3c4d5e', 'g3n0w5p1n001')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Merge the two independent schema histories; no DDL is required."""


def downgrade() -> None:
    """Unmerge the revision graph; the parent schemas remain unchanged."""
