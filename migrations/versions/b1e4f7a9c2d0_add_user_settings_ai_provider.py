"""add user_settings ai_provider (multi-provider AI keys)

Revision ID: b1e4f7a9c2d0
Revises: 78d2e2e1faff
Create Date: 2026-08-19 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b1e4f7a9c2d0'
down_revision = '78d2e2e1faff'
branch_labels = None
depends_on = None


def upgrade():
    # Non-null with a portable server_default so existing rows backfill to "anthropic" — the
    # *_api_key_* columns are reused as generic key storage, so every existing Anthropic key
    # keeps working unchanged. Forward-safe: the column exists before any provider-aware read.
    with op.batch_alter_table('user_settings', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'ai_provider',
                sa.String(length=16),
                server_default='anthropic',
                nullable=False,
            )
        )


def downgrade():
    with op.batch_alter_table('user_settings', schema=None) as batch_op:
        batch_op.drop_column('ai_provider')
