"""account: which version of "what TabberHealth is and isn't" each person has read

Revision ID: d4f8b2c61e07
Revises: c9e3a7f15d20
Create Date: 2026-11-05 14:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'd4f8b2c61e07'
down_revision = 'c9e3a7f15d20'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('account', sa.Column('understood_version', sa.String(16), nullable=True))
    op.add_column('account', sa.Column('understood_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('account', 'understood_at')
    op.drop_column('account', 'understood_version')
