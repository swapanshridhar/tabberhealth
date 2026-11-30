"""A result's wording, range and unit can be any length: some hospitals send a paragraph

Revision ID: b5d2e8f1a374
Revises: a3d9f1c7b264
Create Date: 2026-11-10 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'b5d2e8f1a374'
down_revision = 'a3d9f1c7b264'
branch_labels = None
depends_on = None

COLUMNS = [('lab_result', 'value_text', 100), ('lab_result', 'unit', 40), ('lab_result', 'ref_text', 100), ('vital', 'unit', 20)]


def upgrade() -> None:
    for table, column, length in COLUMNS:
        op.alter_column(table, column, type_=sa.Text(), existing_type=sa.String(length=length))


def downgrade() -> None:
    for table, column, length in COLUMNS:
        op.alter_column(table, column, type_=sa.String(length=length), existing_type=sa.Text(),
                        postgresql_using=f'left({column}, {length})')
