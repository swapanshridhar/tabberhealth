"""document.printed_age: many reports print an age and no birth date

Revision ID: d2b6e8a1c947
Revises: c7f2a9e4d158
Create Date: 2026-11-06 14:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'd2b6e8a1c947'
down_revision = 'c7f2a9e4d158'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('printed_age', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('document', 'printed_age')
