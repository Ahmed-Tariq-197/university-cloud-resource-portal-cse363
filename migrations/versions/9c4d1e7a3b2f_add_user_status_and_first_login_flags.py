"""add user is_active and must_change_password flags

Revision ID: 9c4d1e7a3b2f
Revises: 2b0258b11c6b
Create Date: 2026-12-08 17:15:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '9c4d1e7a3b2f'
down_revision = '2b0258b11c6b'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False)
        )
        batch_op.add_column(
            sa.Column('must_change_password', sa.Boolean(), server_default=sa.text('false'), nullable=False)
        )


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('must_change_password')
        batch_op.drop_column('is_active')
