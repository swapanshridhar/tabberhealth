"""document.date_other: the model read the report's date differently from the rules

Revision ID: a1c5e9d37f42
Revises: d4f8b2c61e07
Create Date: 2026-11-05 21:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'a1c5e9d37f42'
down_revision = 'd4f8b2c61e07'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('date_other', sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column('document', 'date_other')
