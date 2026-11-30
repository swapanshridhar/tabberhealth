"""document.read_seconds: how long reading a report took, for usage numbers

Revision ID: a6b1e4c93d08
Revises: f3a9c0d27b51
Create Date: 2026-11-05 10:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'a6b1e4c93d08'
down_revision = 'f3a9c0d27b51'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('read_seconds', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('document', 'read_seconds')
