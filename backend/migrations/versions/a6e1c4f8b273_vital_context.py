"""How a reading added by hand was taken

Revision ID: a6e1c4f8b273
Revises: f1c7a3e9b528
Create Date: 2026-11-10 21:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'a6e1c4f8b273'
down_revision = 'f1c7a3e9b528'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('vital', sa.Column('context', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('vital', 'context')
