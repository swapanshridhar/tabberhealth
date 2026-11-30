"""An insurance card's details, and whether it shows on the person's emergency card

Revision ID: e4b7c2a9d815
Revises: d8a3f6c2e195
Create Date: 2026-11-07 18:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'e4b7c2a9d815'
down_revision = 'd8a3f6c2e195'
branch_labels = None
depends_on = None

DETAILS = ('insurer', 'plan', 'member_id', 'group_number', 'phone')


def upgrade() -> None:
    for name in DETAILS:
        op.add_column('paper', sa.Column(name, sa.Text(), nullable=True))
    op.add_column('paper', sa.Column('on_emergency_card', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('paper', 'on_emergency_card')
    for name in DETAILS:
        op.drop_column('paper', name)
