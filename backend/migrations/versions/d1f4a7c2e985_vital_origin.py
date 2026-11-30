"""Where each reading came from, by name: the connection (Example Health, a Wyze scale), the export file, or who typed it

Revision ID: d1f4a7c2e985
Revises: d5a8c3e1f740
Create Date: 2026-11-11 09:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'd1f4a7c2e985'
down_revision = 'd5a8c3e1f740'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vital", sa.Column("origin", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("vital", "origin")
