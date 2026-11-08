"""merge the calibration and second-factor migration heads

Revision ID: 899349bf8023
Revises: b0c9d8e7f6a5, b4c5d6e7f8a9
Create Date: 2026-11-07 01:49:14.542314

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '899349bf8023'
down_revision: Union[str, Sequence[str], None] = ('b0c9d8e7f6a5', 'b4c5d6e7f8a9')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:  # healer: ignore — merge revision: joins heads, carries no operations
    """Upgrade schema."""
    pass


def downgrade() -> None:  # healer: ignore — merge revision: joins heads, carries no operations
    """Downgrade schema."""
    pass
