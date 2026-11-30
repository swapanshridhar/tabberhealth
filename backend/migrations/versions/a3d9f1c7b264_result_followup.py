"""Whether an urgent result was followed up, asked once it is no longer new

Revision ID: a3d9f1c7b264
Revises: f2c6a8d4e917
Create Date: 2026-11-09 12:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'a3d9f1c7b264'
down_revision = 'f2c6a8d4e917'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('lab_result', sa.Column('followup', sa.String(length=12), nullable=True))
    op.add_column('lab_result', sa.Column('followup_note', sa.Text(), nullable=True))
    op.add_column('lab_result', sa.Column('followup_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('lab_result', sa.Column('followup_question_id', postgresql.UUID(as_uuid=True),
                                          sa.ForeignKey('question.id', ondelete='SET NULL'), nullable=True))


def downgrade() -> None:
    op.drop_column('lab_result', 'followup_question_id')
    op.drop_column('lab_result', 'followup_at')
    op.drop_column('lab_result', 'followup_note')
    op.drop_column('lab_result', 'followup')
