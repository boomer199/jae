"""shared job catalog: collapse per-user `job` into a global catalog + `job_user_state` overlay,
globalize `import_run`/`job_source`. Forward-only (see downgrade). Data step lives in
jae.jobs.overlay.backfill_shared_catalog so it is unit-tested independently.

Revision ID: 61107dfe202f
Revises: ae2955e56abf
Create Date: 2026-08-10 17:16:43.278169

"""
import sqlalchemy as sa
from alembic import op

from jae.jobs.overlay import backfill_shared_catalog

# revision identifiers, used by Alembic.
revision = '61107dfe202f'
down_revision = 'ae2955e56abf'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Create the per-user overlay table (must exist before the backfill populates it).
    op.create_table(
        'job_user_state',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('job_id', sa.Integer(), nullable=False),
        sa.Column('review_status', sa.String(length=16), server_default='new', nullable=False),
        sa.Column('role_type_id', sa.Integer(), nullable=True),
        sa.Column('deterministic_score', sa.Integer(), nullable=True),
        sa.Column('deterministic_breakdown', sa.JSON(), nullable=True),
        sa.Column('ai_score', sa.Integer(), nullable=True),
        sa.Column('ai_explanation', sa.Text(), nullable=True),
        sa.Column('ai_strengths', sa.JSON(), nullable=True),
        sa.Column('ai_concerns', sa.JSON(), nullable=True),
        sa.Column('ai_flags', sa.JSON(), nullable=True),
        sa.Column('scored_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['job_id'], ['job.id'], name=op.f('fk_job_user_state_job_id_job')),
        sa.ForeignKeyConstraint(
            ['role_type_id'], ['role_type.id'],
            name=op.f('fk_job_user_state_role_type_id_role_type'),
        ),
        sa.ForeignKeyConstraint(
            ['user_id'], ['user.id'], name=op.f('fk_job_user_state_user_id_user')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_job_user_state')),
        sa.UniqueConstraint('user_id', 'job_id', name='uq_job_user_state_user_job'),
    )
    with op.batch_alter_table('job_user_state', schema=None) as batch_op:
        batch_op.create_index(
            'ix_jus_user_status_ai', ['user_id', 'review_status', 'ai_score'], unique=False
        )
        batch_op.create_index(
            'ix_jus_user_status_det',
            ['user_id', 'review_status', 'deterministic_score'],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f('ix_job_user_state_job_id'), ['job_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_job_user_state_user_id'), ['user_id'], unique=False
        )

    # 2. Data collapse/repoint/backfill — runs against the LEGACY job schema (user_id + per-user
    #    columns still present), portable set-based SQL, extracted for unit testing.
    backfill_shared_catalog(op.get_bind())

    # 3. Reshape `job` into the global catalog: drop the per-user columns + their unique/indexes,
    #    add the global dedup_hash unique + catalog indexes.
    with op.batch_alter_table('job', schema=None) as batch_op:
        batch_op.drop_index('ix_job_user_status_active_recent')
        batch_op.drop_index('ix_job_user_status_active_ai')
        batch_op.drop_index('ix_job_user_status_active_det')
        batch_op.drop_index('ix_job_user_id')
        batch_op.drop_index('ix_job_dedup_hash')
        batch_op.drop_constraint('uq_job_user_id', type_='unique')
        batch_op.drop_column('user_id')
        batch_op.drop_column('review_status')
        batch_op.drop_column('role_type_id')
        batch_op.drop_column('deterministic_score')
        batch_op.drop_column('deterministic_breakdown')
        batch_op.drop_column('ai_score')
        batch_op.drop_column('ai_explanation')
        batch_op.drop_column('ai_strengths')
        batch_op.drop_column('ai_concerns')
        batch_op.drop_column('ai_flags')
        batch_op.drop_column('scored_at')
        batch_op.create_unique_constraint('uq_job_dedup_hash', ['dedup_hash'])
        batch_op.create_index(
            'ix_job_active_discovered', ['is_active', 'discovered_at'], unique=False
        )
        batch_op.create_index('ix_job_source_key', ['source_key'], unique=False)

    # 4. Globalize discovery bookkeeping: the crawl is global, so import_run drops user_id.
    with op.batch_alter_table('import_run', schema=None) as batch_op:
        batch_op.drop_index('ix_import_run_user_id')
        batch_op.drop_constraint('fk_import_run_user_id_user', type_='foreignkey')
        batch_op.drop_column('user_id')


def downgrade():
    # Forward-only: the shared-catalog collapse deletes non-canonical job rows and folds per-user
    # state into the overlay, so the original per-user job rows cannot be reconstructed. Restore
    # from a pre-deploy DB snapshot instead. (schedule_settings drop + notification_settings rename
    # are handled by a later task and are likewise not reversed here.)
    raise NotImplementedError("forward-only: shared-catalog collapse is not reversible")
