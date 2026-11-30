"""account.language: simple mode in Hindi

Revision ID: a4d9e7b2c615
Revises: f7a1c3d9e682
Create Date: 2026-11-06 18:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'a4d9e7b2c615'
down_revision = 'f7a1c3d9e682'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('account', sa.Column('language', sa.String(length=5), server_default='en', nullable=False))


def downgrade() -> None:
    op.drop_column('account', 'language')
