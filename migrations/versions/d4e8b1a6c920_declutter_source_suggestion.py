"""declutter source_suggestion: add company_name + careers_url, make source_type/key nullable

Revision ID: d4e8b1a6c920
Revises: 2d6d3806bc08
Create Date: 2026-08-19 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd4e8b1a6c920'
down_revision = '2d6d3806bc08'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('source_suggestion', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('company_name', sa.String(length=255), nullable=False, server_default='')
        )
        batch_op.add_column(sa.Column('careers_url', sa.Text(), nullable=True))
        batch_op.alter_column('source_type', existing_type=sa.String(length=32), nullable=True)
        batch_op.alter_column('key', existing_type=sa.String(length=128), nullable=True)

    # Backfill legacy rows (which predate company_name) from their old label/key.
    op.execute(
        "UPDATE source_suggestion SET company_name = COALESCE(label, key, '') "
        "WHERE company_name = '' OR company_name IS NULL"
    )


def downgrade():
    with op.batch_alter_table('source_suggestion', schema=None) as batch_op:
        batch_op.alter_column('key', existing_type=sa.String(length=128), nullable=False)
        batch_op.alter_column('source_type', existing_type=sa.String(length=32), nullable=False)
        batch_op.drop_column('careers_url')
        batch_op.drop_column('company_name')
