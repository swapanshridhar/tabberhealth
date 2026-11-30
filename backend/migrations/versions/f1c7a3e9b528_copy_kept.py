"""A report the person said isn't a copy of an earlier one, so reading it again doesn't ask again

Revision ID: f1c7a3e9b528
Revises: e6b2d9a4c317
Create Date: 2026-11-10 23:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'f1c7a3e9b528'
down_revision = 'e6b2d9a4c317'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('copy_kept', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('document', 'copy_kept')
