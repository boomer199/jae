"""add source suggestion

Revision ID: 78d2e2e1faff
Revises: 55c6bc9dc381
Create Date: 2026-08-13 12:05:54.306884

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '78d2e2e1faff'
down_revision = '55c6bc9dc381'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'source_suggestion',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('source_type', sa.String(length=32), nullable=False),
        sa.Column('key', sa.String(length=128), nullable=False),
        sa.Column('label', sa.String(length=255), nullable=False),
        sa.Column('config', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=16), server_default='pending', nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('resulting_job_source_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ['resulting_job_source_id'], ['job_source.id'],
            name=op.f('fk_source_suggestion_resulting_job_source_id_job_source'),
        ),
        sa.ForeignKeyConstraint(
            ['user_id'], ['user.id'], name=op.f('fk_source_suggestion_user_id_user')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_source_suggestion')),
    )
    with op.batch_alter_table('source_suggestion', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_source_suggestion_user_id'), ['user_id'], unique=False
        )


def downgrade():
    with op.batch_alter_table('source_suggestion', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_source_suggestion_user_id'))

    op.drop_table('source_suggestion')
