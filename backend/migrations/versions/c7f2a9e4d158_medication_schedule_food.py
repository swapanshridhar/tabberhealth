"""medication.schedule and medication.food: doses that aren't every day, and how they're taken with food

Revision ID: c7f2a9e4d158
Revises: b8e4d1f6a273
Create Date: 2026-11-06 12:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'c7f2a9e4d158'
down_revision = 'b8e4d1f6a273'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('medication', sa.Column('schedule', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                          nullable=True))
    op.add_column('medication', sa.Column('food', sa.String(length=12), nullable=True))


def downgrade() -> None:
    op.drop_column('medication', 'food')
    op.drop_column('medication', 'schedule')
