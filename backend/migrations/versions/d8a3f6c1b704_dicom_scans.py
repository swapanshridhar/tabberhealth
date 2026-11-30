"""dicom: scan files and how they're grouped into studies, series and images

Revision ID: d8a3f6c1b704
Revises: a1c8e5d2f604
Create Date: 2026-11-07 10:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'd8a3f6c1b704'
down_revision = 'a1c8e5d2f604'
branch_labels = None
depends_on = None


def _id() -> sa.Column:
    return sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True)


def _at() -> sa.Column:
    return sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        'scan_import',
        _id(),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('uploaded_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('bytes_in', sa.BigInteger(), nullable=False),
        sa.Column('bytes_read', sa.BigInteger(), nullable=False),
        sa.Column('images_added', sa.Integer(), nullable=False),
        sa.Column('images_known', sa.Integer(), nullable=False),
        sa.Column('studies', postgresql.JSONB(), nullable=False),
        sa.Column('notes', postgresql.JSONB(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        _at(),
    )
    op.create_index('ix_scan_import_person_id', 'scan_import', ['person_id'])
    op.create_table(
        'dicom_study',
        _id(),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('imaging_study_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('imaging_study.id', ondelete='SET NULL'), nullable=True),
        sa.Column('uploaded_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True),
        sa.Column('study_uid', sa.String(length=128), nullable=False),
        sa.Column('modality', sa.String(length=20), nullable=False),
        sa.Column('body_part', sa.String(length=200), nullable=True),
        sa.Column('studied_on', sa.Date(), nullable=True),
        sa.Column('facility', sa.String(length=200), nullable=True),
        sa.Column('ordered_by', sa.String(length=200), nullable=True),
        sa.Column('printed_name', sa.Text(), nullable=True),
        sa.Column('printed_birth_date', sa.Date(), nullable=True),
        sa.Column('printed_age', sa.Integer(), nullable=True),
        sa.Column('person_check', sa.String(length=20), nullable=True),
        sa.Column('person_hint', postgresql.JSONB(), nullable=True),
        _at(),
        sa.UniqueConstraint('person_id', 'study_uid'),
    )
    op.create_index('ix_dicom_study_person_id', 'dicom_study', ['person_id'])
    op.create_index('ix_dicom_study_imaging_study_id', 'dicom_study', ['imaging_study_id'])
    op.create_table(
        'dicom_series',
        _id(),
        sa.Column('study_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('dicom_study.id', ondelete='CASCADE'), nullable=False),
        sa.Column('series_uid', sa.String(length=128), nullable=False),
        sa.Column('number', sa.Integer(), nullable=True),
        sa.Column('modality', sa.String(length=16), nullable=True),
        sa.Column('description', sa.String(length=200), nullable=True),
        _at(),
        sa.UniqueConstraint('study_id', 'series_uid'),
    )
    op.create_index('ix_dicom_series_study_id', 'dicom_series', ['study_id'])
    op.create_table(
        'dicom_image',
        _id(),
        sa.Column('series_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('dicom_series.id', ondelete='CASCADE'), nullable=False),
        sa.Column('sop_uid', sa.String(length=128), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False),
        sa.Column('instance', sa.Integer(), nullable=True),
        sa.Column('frames', sa.Integer(), nullable=False),
        _at(),
        sa.UniqueConstraint('series_id', 'sop_uid'),
    )
    op.create_index('ix_dicom_image_series_id', 'dicom_image', ['series_id'])
    op.create_index('ix_dicom_image_sha256', 'dicom_image', ['sha256'])


def downgrade() -> None:
    op.drop_table('dicom_image')
    op.drop_table('dicom_series')
    op.drop_table('dicom_study')
    op.drop_table('scan_import')
