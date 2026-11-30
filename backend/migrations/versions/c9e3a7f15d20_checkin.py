"""checkin: how someone is feeling, in a few taps

Revision ID: c9e3a7f15d20
Revises: b2d7f5e81a46
Create Date: 2026-11-05 12:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'c9e3a7f15d20'
down_revision = 'b2d7f5e81a46'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    op.create_table(
        'checkin',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('account_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('feeling', sa.Integer(), nullable=False),
        sa.Column('energy', sa.Integer(), nullable=True),
        sa.Column('sleep', sa.Integer(), nullable=True),
        sa.Column('pain', sa.Integer(), nullable=True),
        sa.Column('mood', sa.Integer(), nullable=True),
        sa.Column('symptoms', JSON, nullable=False, server_default='[]'),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('note_private', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_checkin_person_id', 'checkin', ['person_id'])
    op.create_index('ix_checkin_day', 'checkin', ['day'])


def downgrade() -> None:
    op.drop_table('checkin')
