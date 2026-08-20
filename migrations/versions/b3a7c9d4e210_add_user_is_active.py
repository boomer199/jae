"""add user is_active

Revision ID: b3a7c9d4e210
Revises: 78d2e2e1faff
Create Date: 2026-08-19 09:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b3a7c9d4e210'
down_revision = '78d2e2e1faff'
branch_labels = None
depends_on = None


def upgrade():
    # New enable/disable flag backing the admin panel. server_default true() makes existing rows
    # active on upgrade; the explicit backfill covers any driver that leaves NULLs. Portable
    # across SQLite and Postgres.
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False)
        )
    op.execute('UPDATE "user" SET is_active = true WHERE is_active IS NULL')


def downgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.drop_column('is_active')
