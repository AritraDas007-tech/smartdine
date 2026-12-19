"""add table_session_id, skipped, nullable rating, and unique order_id to reviews

Revision ID: e9b2d4f1a307
Revises: d8a1f3c92b10
Create Date: 2026-12-19 12:48:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e9b2d4f1a307'
down_revision: Union[str, None] = 'd8a1f3c92b10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('reviews', schema=None) as batch_op:
        batch_op.add_column(sa.Column('table_session_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('skipped', sa.Boolean(), server_default=sa.text('0'), nullable=False))
        batch_op.alter_column('rating', existing_type=sa.Integer(), nullable=True)
        batch_op.create_index(batch_op.f('ix_reviews_table_session_id'), ['table_session_id'], unique=False)
        batch_op.create_foreign_key(
            'fk_reviews_table_session_id',
            'table_sessions',
            ['table_session_id'],
            ['id'],
            ondelete='SET NULL',
        )
        batch_op.create_unique_constraint('uq_reviews_order_id', ['order_id'])


def downgrade() -> None:
    with op.batch_alter_table('reviews', schema=None) as batch_op:
        batch_op.drop_constraint('uq_reviews_order_id', type_='unique')
        batch_op.drop_constraint('fk_reviews_table_session_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_reviews_table_session_id'))
        batch_op.alter_column('rating', existing_type=sa.Integer(), nullable=False)
        batch_op.drop_column('skipped')
        batch_op.drop_column('table_session_id')
