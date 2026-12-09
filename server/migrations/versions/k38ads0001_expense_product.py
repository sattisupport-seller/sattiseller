"""Расход на рекламу — для конкретного товара (К-38, владелец 7.12).

Revision ID: k38ads0001
Revises: k38mkt0001
Create Date: 2026-12-07 23:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'k38ads0001'
down_revision: str | None = 'k38mkt0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('expense_entries') as batch:
        batch.add_column(sa.Column('product_id', sa.String(length=32), nullable=True))
        batch.create_index('ix_expense_entries_product_id', ['product_id'])


def downgrade() -> None:
    with op.batch_alter_table('expense_entries') as batch:
        batch.drop_index('ix_expense_entries_product_id')
        batch.drop_column('product_id')
