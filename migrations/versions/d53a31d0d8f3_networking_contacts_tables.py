"""networking contacts tables

Revision ID: d53a31d0d8f3
Revises: d4e8b1a6c920
Create Date: 2026-08-30 11:33:05.918311

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd53a31d0d8f3'
down_revision = 'd4e8b1a6c920'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('contact',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('company', sa.String(length=255), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('relationship', sa.String(length=32), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('linkedin_url', sa.String(length=512), nullable=False),
    sa.Column('notes', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=True),
    sa.Column('favorite_company_id', sa.Integer(), nullable=True),
    sa.Column('draft_subject', sa.String(length=255), nullable=False),
    sa.Column('draft_body', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['application_id'], ['application.id'], name=op.f('fk_contact_application_id_application')),
    sa.ForeignKeyConstraint(['favorite_company_id'], ['favorite_company.id'], name=op.f('fk_contact_favorite_company_id_favorite_company')),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_contact_user_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_contact'))
    )
    with op.batch_alter_table('contact', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contact_application_id'), ['application_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_contact_favorite_company_id'), ['favorite_company_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_contact_user_id'), ['user_id'], unique=False)

    op.create_table('contact_interaction',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('contact_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('due_at', sa.DateTime(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['contact_id'], ['contact.id'], name=op.f('fk_contact_interaction_contact_id_contact')),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('fk_contact_interaction_user_id_user')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_contact_interaction'))
    )
    with op.batch_alter_table('contact_interaction', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contact_interaction_contact_id'), ['contact_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_contact_interaction_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_contact_interaction_user_status_due', ['user_id', 'status', 'due_at'], unique=False)


def downgrade():
    with op.batch_alter_table('contact_interaction', schema=None) as batch_op:
        batch_op.drop_index('ix_contact_interaction_user_status_due')
        batch_op.drop_index(batch_op.f('ix_contact_interaction_user_id'))
        batch_op.drop_index(batch_op.f('ix_contact_interaction_contact_id'))
    op.drop_table('contact_interaction')

    with op.batch_alter_table('contact', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_contact_user_id'))
        batch_op.drop_index(batch_op.f('ix_contact_favorite_company_id'))
        batch_op.drop_index(batch_op.f('ix_contact_application_id'))
    op.drop_table('contact')
