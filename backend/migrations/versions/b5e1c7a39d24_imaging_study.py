"""imaging_study: scans and X-rays, with what the radiologist wrote

Revision ID: b5e1c7a39d24
Revises: a4d9e7b2c615
Create Date: 2026-11-06 19:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'b5e1c7a39d24'
down_revision = 'a4d9e7b2c615'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'imaging_study',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('document.id', ondelete='CASCADE'), nullable=True),
        sa.Column('modality', sa.String(length=20), nullable=False, server_default='other'),
        sa.Column('body_part', sa.String(length=200), nullable=True),
        sa.Column('studied_on', sa.Date(), nullable=True),
        sa.Column('facility', sa.String(length=200), nullable=True),
        sa.Column('ordered_by', sa.String(length=200), nullable=True),
        sa.Column('findings', sa.Text(), nullable=True),
        sa.Column('impression', sa.Text(), nullable=True),
        sa.Column('follow_up', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=12), nullable=False, server_default='pending'),
        sa.Column('not_on_page', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_imaging_study_person_id', 'imaging_study', ['person_id'])
    op.create_index('ix_imaging_study_document_id', 'imaging_study', ['document_id'])


def downgrade() -> None:
    op.drop_table('imaging_study')
