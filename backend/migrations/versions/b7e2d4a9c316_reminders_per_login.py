"""Each login's own ntfy topic, and the two switches that let reminders about a person reach it

Revision ID: b7e2d4a9c316
Revises: e4b7c2a9d815
Create Date: 2026-11-07 20:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'b7e2d4a9c316'
down_revision = 'e4b7c2a9d815'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('account', sa.Column('ntfy_topic', sa.Text(), nullable=True))
    op.add_column('grant', sa.Column('reminders_wanted', sa.Boolean(), nullable=True))
    op.add_column('grant', sa.Column('reminders_allowed', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('grant', 'reminders_allowed')
    op.drop_column('grant', 'reminders_wanted')
    op.drop_column('account', 'ntfy_topic')
