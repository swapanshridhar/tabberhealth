"""document.reading_gaps: pages of a report the reader didn't finish

Revision ID: b8e4d1f6a273
Revises: a1c5e9d37f42
Create Date: 2026-11-06 10:30:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'b8e4d1f6a273'
down_revision = 'a1c5e9d37f42'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('reading_gaps', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                        nullable=True))


def downgrade() -> None:
    op.drop_column('document', 'reading_gaps')
