"""Номер заказа как в кабинете Kaspi и причина отмены (К-37, реальный магазин 30.11).

Revision ID: k37ord0001
Revises: k33b1pay0001
Create Date: 2026-11-30 14:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'k37ord0001'
down_revision: str | None = 'k33b1pay0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('orders') as batch:
        batch.add_column(sa.Column('kaspi_code', sa.String(length=32), nullable=True))
        batch.add_column(sa.Column('cancel_reason', sa.String(length=60), nullable=True))
        batch.create_index('ix_orders_kaspi_code', ['kaspi_code'])


def downgrade() -> None:
    with op.batch_alter_table('orders') as batch:
        batch.drop_index('ix_orders_kaspi_code')
        batch.drop_column('cancel_reason')
        batch.drop_column('kaspi_code')
