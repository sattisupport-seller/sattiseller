"""Маркетинг на единицу товара в затратах (К-38, владелец 7.12).

Revision ID: k38mkt0001
Revises: k38cost0001
Create Date: 2026-12-07 22:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'k38mkt0001'
down_revision: str | None = 'k38cost0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('product_cost_versions') as batch:
        batch.add_column(sa.Column('marketing_minor', sa.BigInteger(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('product_cost_versions') as batch:
        batch.drop_column('marketing_minor')
