"""A person's photo, shown in place of their initial

Revision ID: c7e4a2f6d183
Revises: b5d2e8f1a374
Create Date: 2026-11-09 17:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'c7e4a2f6d183'
down_revision = 'b5d2e8f1a374'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('person', sa.Column('photo_sha256', sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column('person', 'photo_sha256')
