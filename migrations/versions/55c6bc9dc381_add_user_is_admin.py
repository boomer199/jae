"""add user is_admin

Revision ID: 55c6bc9dc381
Revises: c17ab3ef8a02
Create Date: 2026-08-13 12:05:40.920019

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '55c6bc9dc381'
down_revision = 'c17ab3ef8a02'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_admin', sa.Boolean(), server_default=sa.false(), nullable=False))

    # The repo owner is the MIN-id user; promote them to admin so the source-suggestion queue
    # has a reviewer from day one. Quoted "user" because it's a reserved word; portable across
    # SQLite and Postgres.
    op.execute('UPDATE "user" SET is_admin = true WHERE id = (SELECT MIN(id) FROM "user")')


def downgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.drop_column('is_admin')
