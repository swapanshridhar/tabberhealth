"""What a file import brought in, shown to the person who added it

Revision ID: c9d4e2f1a706
Revises: c3e7a1d95f20
Create Date: 2026-11-07 10:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'c9d4e2f1a706'
down_revision = 'c3e7a1d95f20'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('import_report', postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), 'sqlite'), nullable=True))


def downgrade() -> None:
    op.drop_column('document', 'import_report')
