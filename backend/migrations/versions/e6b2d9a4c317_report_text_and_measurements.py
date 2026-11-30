"""A test's printed words as read, and the figures on it that aren't lab values

Revision ID: e6b2d9a4c317
Revises: c4e8a1f7b263
Create Date: 2026-11-10 20:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'e6b2d9a4c317'
down_revision = 'c4e8a1f7b263'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('imaging_study', sa.Column('report_text', sa.Text(), nullable=True))
    op.add_column('imaging_study', sa.Column('measurements', postgresql.JSONB(), nullable=False, server_default='[]'))


def downgrade() -> None:
    op.drop_column('imaging_study', 'measurements')
    op.drop_column('imaging_study', 'report_text')
