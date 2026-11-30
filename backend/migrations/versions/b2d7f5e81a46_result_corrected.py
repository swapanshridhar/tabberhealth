"""lab_result.corrected: what a person fixed in what was read, for reading accuracy

Revision ID: b2d7f5e81a46
Revises: a6b1e4c93d08
Create Date: 2026-11-05 11:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'b2d7f5e81a46'
down_revision = 'a6b1e4c93d08'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('lab_result', sa.Column('corrected', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                          server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('lab_result', 'corrected')
