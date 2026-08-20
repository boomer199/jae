"""watch rule advanced_conditions

Revision ID: c4d9a1f7e83b
Revises: 78d2e2e1faff
Create Date: 2026-08-19 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4d9a1f7e83b'
down_revision = '78d2e2e1faff'
branch_labels = None
depends_on = None


def upgrade():
    # Nullable JSON column; forward-safe -- NULL means "use the simple title/description
    # keyword match" (fully backward compatible). sa.JSON() is portable (Postgres JSON /
    # SQLite TEXT-backed JSON1), matching the other JSON columns on watch_rule.
    with op.batch_alter_table('watch_rule', schema=None) as batch_op:
        batch_op.add_column(sa.Column('advanced_conditions', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('watch_rule', schema=None) as batch_op:
        batch_op.drop_column('advanced_conditions')
