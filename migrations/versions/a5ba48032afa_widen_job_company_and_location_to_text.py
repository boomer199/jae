"""widen job company and location to text

job.company and job.location were String(255), but SQLite never enforced that limit, so
scraped postings landed values up to 482 (company) and 577 (location) chars — a garbage
company name and Workday's concatenated multi-location strings. Postgres DOES enforce
varchar(255), so those rows fail to copy during the SQLite->Postgres migration. Both are
unbounded scraped free-text, so widen them to Text (matching apply_url/description).

Revision ID: a5ba48032afa
Revises: 42d3a22be0e4
Create Date: 2026-07-30 15:38:55.100998

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a5ba48032afa'
down_revision = '42d3a22be0e4'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("job", schema=None) as batch_op:
        batch_op.alter_column(
            "company",
            existing_type=sa.String(length=255),
            type_=sa.Text(),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "location",
            existing_type=sa.String(length=255),
            type_=sa.Text(),
            existing_nullable=False,
        )


def downgrade():
    # Best-effort reversal; on Postgres this fails if any row exceeds 255 chars (dev-only).
    with op.batch_alter_table("job", schema=None) as batch_op:
        batch_op.alter_column(
            "location",
            existing_type=sa.Text(),
            type_=sa.String(length=255),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "company",
            existing_type=sa.Text(),
            type_=sa.String(length=255),
            existing_nullable=False,
        )
