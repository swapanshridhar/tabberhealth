"""period: cycle tracking

Revision ID: e3c8f1a6b250
Revises: d2b6e8a1c947
Create Date: 2026-11-06 16:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'e3c8f1a6b250'
down_revision = 'd2b6e8a1c947'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'period',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('started_on', sa.Date(), nullable=False),
        sa.Column('ended_on', sa.Date(), nullable=True),
        sa.Column('flow', sa.String(length=10), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.UniqueConstraint('person_id', 'started_on'),
    )
    op.create_index('ix_period_person_id', 'period', ['person_id'])


def downgrade() -> None:
    op.drop_index('ix_period_person_id', table_name='period')
    op.drop_table('period')
