"""What came of a visit: the diagnoses made there and the medicines started, changed or stopped

Revision ID: b8d2e5f1a374
Revises: a6e1c4f8b273
Create Date: 2026-11-11 03:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'b8d2e5f1a374'
down_revision = 'a6e1c4f8b273'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, column in (("medication", "visit_id"), ("medication", "stop_visit_id"), ("profile_item", "visit_id")):
        op.add_column(table, sa.Column(column, postgresql.UUID(as_uuid=True), nullable=True))
        op.create_foreign_key(f"fk_{table}_{column}", table, "visit", [column], ["id"], ondelete="SET NULL")
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table, column in (("profile_item", "visit_id"), ("medication", "stop_visit_id"), ("medication", "visit_id")):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
        op.drop_constraint(f"fk_{table}_{column}", table, type_="foreignkey")
        op.drop_column(table, column)
