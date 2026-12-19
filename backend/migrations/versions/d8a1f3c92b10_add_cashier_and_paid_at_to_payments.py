"""add cashier_id and paid_at to payments

Revision ID: d8a1f3c92b10
Revises: c4c204265d2b
Create Date: 2026-12-19 11:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8a1f3c92b10'
down_revision: Union[str, None] = 'c4c204265d2b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('payments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('cashier_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(batch_op.f('ix_payments_cashier_id'), ['cashier_id'], unique=False)
        batch_op.create_foreign_key('fk_payments_cashier_id_users', 'users', ['cashier_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('payments', schema=None) as batch_op:
        batch_op.drop_constraint('fk_payments_cashier_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_payments_cashier_id'))
        batch_op.drop_column('paid_at')
        batch_op.drop_column('cashier_id')
