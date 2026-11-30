"""Any test, not only scans; notes and details on reports; a doctors history

Revision ID: c4e8a1f7b263
Revises: d8a3f6b1c052
Create Date: 2026-11-09 23:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'c4e8a1f7b263'
down_revision = 'd8a3f6b1c052'
branch_labels = None
depends_on = None

TABLES = ('document', 'imaging_study')


def upgrade() -> None:
    for t in TABLES:
        op.add_column(t, sa.Column('clinic_address', sa.String(500), nullable=True))
        op.add_column(t, sa.Column('performed_by', sa.String(200), nullable=True))
        op.add_column(t, sa.Column('ordered_on', sa.Date(), nullable=True))
        op.add_column(t, sa.Column('my_understanding', sa.Text(), nullable=True))
        op.add_column(t, sa.Column('doctor_said', sa.Text(), nullable=True))
        op.add_column(t, sa.Column('details_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('imaging_study', sa.Column('test_name', sa.String(200), nullable=True))
    op.add_column('profile_item', sa.Column('diagnosed_by', sa.String(200), nullable=True))
    op.add_column('visit', sa.Column('referred_by', sa.String(200), nullable=True))
    op.add_column('connection', sa.Column('granted_scope', sa.Text(), nullable=True))
    op.add_column('connection_item', sa.Column('people', postgresql.JSONB(), nullable=True))
    op.create_table(
        'doctor_merge',
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('kind', sa.String(10), primary_key=True),
        sa.Column('name_key', sa.String(200), primary_key=True),
        sa.Column('into_key', sa.String(200), nullable=False),
    )
    # What a person already confirmed counts as checked. A report placed without asking was never looked at.
    op.execute("UPDATE imaging_study SET details_checked_at = now() WHERE status = 'confirmed'")
    op.execute("UPDATE document SET details_checked_at = now() WHERE status = 'done' AND NOT auto_accept AND source <> 'smart'")


def downgrade() -> None:
    op.drop_table('doctor_merge')
    op.drop_column('connection_item', 'people')
    op.drop_column('connection', 'granted_scope')
    op.drop_column('visit', 'referred_by')
    op.drop_column('profile_item', 'diagnosed_by')
    op.drop_column('imaging_study', 'test_name')
    for t in TABLES:
        for c in ('details_checked_at', 'doctor_said', 'my_understanding', 'ordered_on', 'performed_by', 'clinic_address'):
            op.drop_column(t, c)
