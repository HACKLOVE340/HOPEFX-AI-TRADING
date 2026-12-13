"""merge the community-storage and workspace-pin migration heads

Revision ID: 84b09a0e15f5
Revises: cm1a2b3c4d5e, g3n0w5p1n001
Create Date: 2026-12-13 02:15:00

Both cm1a2b3c4d5e (community durable storage, 2026-12-07) and g3n0w5p1n001
(assistant workspace pins, 2026-12-08) descend from 7f896d29f196, so main had
two heads and every `alembic upgrade head` stopped with "Multiple head
revisions are present". This revision joins them and carries no operations,
so no table, column or row is touched and neither parent is rewritten (a
database already stamped at either parent upgrades cleanly).
"""

from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "84b09a0e15f5"  # pragma: allowlist secret - an alembic revision id
down_revision: Union[str, Sequence[str], None] = ("cm1a2b3c4d5e", "g3n0w5p1n001")  # pragma: allowlist secret - alembic revision ids
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:  # healer: ignore — merge revision: joins heads, carries no operations
    """Upgrade schema."""


def downgrade() -> None:  # healer: ignore — merge revision: joins heads, carries no operations
    """Downgrade schema."""
