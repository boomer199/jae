"""backfill ghosted stages

Revision ID: 107535f6cd69
Revises: da1df65dea02
Create Date: 2026-08-03 21:12:34.826012

"""
from alembic import op

from jae.pipeline.stages import backfill_ghosted_stages

# revision identifiers, used by Alembic.
revision = '107535f6cd69'
down_revision = 'da1df65dea02'
branch_labels = None
depends_on = None


def upgrade():
    backfill_ghosted_stages(op.get_bind())


def downgrade():
    op.execute("DELETE FROM stage WHERE key = 'ghosted'")
