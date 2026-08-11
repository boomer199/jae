"""discrete notify cadence, drop schedule_settings

Revision ID: 0ceef1e27541
Revises: 61107dfe202f
Create Date: 2026-08-11 09:55:19.151166

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0ceef1e27541'
down_revision = '61107dfe202f'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('notification_settings', schema=None) as batch_op:
        batch_op.alter_column(
            'favorites_watch_minutes',
            new_column_name='notify_interval_minutes',
            existing_type=sa.Integer(),
            existing_server_default='30',
        )
        batch_op.alter_column(
            'favorites_watch_last_at',
            new_column_name='last_notify_at',
            existing_type=sa.DateTime(),
        )

    # Backfill any existing free-form value to the nearest allowed step in the discrete
    # {15,30,...,120} set (rounded up -- never notifies less often than the prior setting).
    op.execute(
        """
        UPDATE notification_settings
        SET notify_interval_minutes = CASE
            WHEN notify_interval_minutes <= 15 THEN 15
            WHEN notify_interval_minutes <= 30 THEN 30
            WHEN notify_interval_minutes <= 45 THEN 45
            WHEN notify_interval_minutes <= 60 THEN 60
            WHEN notify_interval_minutes <= 75 THEN 75
            WHEN notify_interval_minutes <= 90 THEN 90
            WHEN notify_interval_minutes <= 105 THEN 105
            ELSE 120
        END
        """
    )

    op.drop_table('schedule_settings')


def downgrade():
    raise NotImplementedError("forward-only: discrete notify cadence drop is not reversible")
