"""add user email_verified

Revision ID: 2d6d3806bc08
Revises: 78d2e2e1faff
Create Date: 2026-08-19 21:43:32.902250

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '2d6d3806bc08'
down_revision = 'b3a7c9d4e210'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('email_verified', sa.Boolean(), server_default=sa.false(), nullable=False)
        )

    # Backfill every pre-existing account to verified so the current users are never locked out
    # or nagged. Quoted "user" (reserved word); portable across SQLite and Postgres.
    op.execute('UPDATE "user" SET email_verified = true')


def downgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.drop_column('email_verified')
