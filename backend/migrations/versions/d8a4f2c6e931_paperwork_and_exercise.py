"""Paperwork and exercise, the first sections a household switches on; a reminder can come from a paper's expiry date

Revision ID: d8a4f2c6e931
Revises: d8a3f6c1b704
Create Date: 2026-11-07 18:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'd8a4f2c6e931'
down_revision = 'd8a3f6c1b704'
branch_labels = None
depends_on = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        'paper',
        sa.Column('id', uuid, primary_key=True),
        sa.Column('person_id', uuid, sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('dated_on', sa.Date(), nullable=True),
        sa.Column('expires_on', sa.Date(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('added_by', uuid, sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_paper_person_id', 'paper', ['person_id'])
    op.create_table(
        'paper_file',
        sa.Column('id', uuid, primary_key=True),
        sa.Column('paper_id', uuid, sa.ForeignKey('paper.id', ondelete='CASCADE'), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('filename', sa.String(length=300), nullable=False),
        sa.Column('mime', sa.String(length=100), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=True),
        sa.Column('text_status', sa.String(length=10), nullable=False),
    )
    op.create_index('ix_paper_file_paper_id', 'paper_file', ['paper_id'])
    op.create_index('ix_paper_file_sha256', 'paper_file', ['sha256'])
    op.create_table(
        'workout',
        sa.Column('id', uuid, primary_key=True),
        sa.Column('person_id', uuid, sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('minutes', sa.Integer(), nullable=False),
        sa.Column('distance', sa.Float(), nullable=True),
        sa.Column('distance_unit', sa.String(length=2), nullable=True),
        sa.Column('effort', sa.String(length=10), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('source', sa.String(length=30), nullable=False),
        sa.Column('external_id', sa.String(length=200), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.UniqueConstraint('person_id', 'source', 'external_id'),
    )
    op.create_index('ix_workout_person_id', 'workout', ['person_id'])
    op.create_index('ix_workout_day', 'workout', ['day'])
    op.add_column('reminder', sa.Column('paper_id', uuid, sa.ForeignKey('paper.id', ondelete='SET NULL'), nullable=True))
    op.create_index('ix_reminder_paper_id', 'reminder', ['paper_id'])


def downgrade() -> None:
    op.drop_index('ix_reminder_paper_id', table_name='reminder')
    op.drop_column('reminder', 'paper_id')
    op.drop_index('ix_workout_day', table_name='workout')
    op.drop_index('ix_workout_person_id', table_name='workout')
    op.drop_table('workout')
    op.drop_index('ix_paper_file_sha256', table_name='paper_file')
    op.drop_index('ix_paper_file_paper_id', table_name='paper_file')
    op.drop_table('paper_file')
    op.drop_index('ix_paper_person_id', table_name='paper')
    op.drop_table('paper')
    op.execute("DELETE FROM setting WHERE key = 'sections'")
