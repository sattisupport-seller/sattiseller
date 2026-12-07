"""Затраты «ко всей истории» у товара с уже введёнными затратами (К-38, владелец 7.12).

Revision ID: k38cost0001
Revises: k37exp0001
Create Date: 2026-12-07 20:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'k38cost0001'
down_revision: str | None = 'k37exp0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('product_cost_versions') as batch:
        batch.add_column(sa.Column('superseded_by', sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('product_cost_versions') as batch:
        batch.drop_column('superseded_by')
