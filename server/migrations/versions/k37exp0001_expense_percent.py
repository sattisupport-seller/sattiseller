"""Расход «% от оборота» (К-37, просьба владельца 30.11): процент от чистых продаж вместо суммы.

Revision ID: k37exp0001
Revises: k37ord0001
Create Date: 2026-11-30 18:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'k37exp0001'
down_revision: str | None = 'k37ord0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('expense_entries') as batch:
        batch.add_column(sa.Column('percent_bp', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('expense_entries') as batch:
        batch.drop_column('percent_bp')
