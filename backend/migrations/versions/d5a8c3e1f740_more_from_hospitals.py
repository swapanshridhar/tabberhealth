"""More from a hospital: a visit note on the person's own visit it came from, and a hospital's medicine waiting for the
person to say whether they take it.

Revision ID: d5a8c3e1f740
Revises: c4e7a1d9f362
Create Date: 2026-11-10 12:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'd5a8c3e1f740'
down_revision = 'c4e7a1d9f362'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document", sa.Column("visit_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("visit.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_document_visit_id", "document", ["visit_id"])
    op.add_column("connection_item", sa.Column("offer", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("connection_item", "offer")
    op.drop_index("ix_document_visit_id", table_name="document")
    op.drop_column("document", "visit_id")
