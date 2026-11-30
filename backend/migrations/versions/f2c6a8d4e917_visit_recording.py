"""Recording a visit: its transcript and suggestions on the visit, and each recording on its way to words

Revision ID: f2c6a8d4e917
Revises: b7e2d4a9c316
Create Date: 2026-11-07 20:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'f2c6a8d4e917'
down_revision = 'b7e2d4a9c316'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('visit', sa.Column('transcript', sa.Text(), nullable=True))
    op.add_column('visit', sa.Column('suggestions', sa.Text(), nullable=True))
    op.create_table(
        'visit_recording',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('visit_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('visit.id', ondelete='CASCADE'), nullable=False),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('recorded_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('mime', sa.String(length=80), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False),
        sa.Column('seconds', sa.Integer(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_visit_recording_visit_id', 'visit_recording', ['visit_id'])
    op.create_index('ix_visit_recording_person_id', 'visit_recording', ['person_id'])


def downgrade() -> None:
    op.drop_index('ix_visit_recording_person_id', table_name='visit_recording')
    op.drop_index('ix_visit_recording_visit_id', table_name='visit_recording')
    op.drop_table('visit_recording')
    op.drop_column('visit', 'suggestions')
    op.drop_column('visit', 'transcript')
