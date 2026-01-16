"""add img_urls to comments

Revision ID: 9bf6e1ffab03
Revises: 2f743e0303cd
Create Date: 2026-01-07 01:51:43.334865

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9bf6e1ffab03'
down_revision: Union[str, Sequence[str], None] = '2f743e0303cd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
