"""Connections that bring a person's records in from a health system or Whoop, and what each brought in

Revision ID: d8a3f6c2e195
Revises: d8a4f2c6e931
Create Date: 2026-11-07 16:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'd8a3f6c2e195'
down_revision = 'd8a4f2c6e931'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'connection',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), nullable=False),
        sa.Column('service', sa.String(20), nullable=False),
        sa.Column('base_url', sa.String(500), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('started_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True),
        sa.Column('oauth_state', sa.String(64), nullable=True),
        sa.Column('oauth_verifier', sa.Text(), nullable=True),
        sa.Column('oauth_started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('endpoints', postgresql.JSONB(), nullable=False),
        sa.Column('access_token', sa.Text(), nullable=True),
        sa.Column('refresh_token', sa.Text(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('source_ref', sa.String(200), nullable=True),
        sa.Column('printed_name', sa.String(200), nullable=True),
        sa.Column('printed_birth_date', sa.Date(), nullable=True),
        sa.Column('cursor', postgresql.JSONB(), nullable=False),
        sa.Column('last_tried_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_ok_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('summary', sa.String(300), nullable=True),
        sa.Column('error', sa.String(300), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_connection_person_id', 'connection', ['person_id'])
    op.create_index('ix_connection_oauth_state', 'connection', ['oauth_state'])
    op.create_table(
        'connection_item',
        sa.Column('person_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('person.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('source', sa.String(520), primary_key=True),
        sa.Column('ref', sa.String(200), primary_key=True),
        sa.Column('version', sa.String(100), nullable=True),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('document.id', ondelete='SET NULL'), nullable=True),
        sa.Column('profile_item_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('profile_item.id', ondelete='SET NULL'), nullable=True),
        sa.Column('at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_connection_item_document_id', 'connection_item', ['document_id'])


def downgrade() -> None:
    op.drop_index('ix_connection_item_document_id', table_name='connection_item')
    op.drop_table('connection_item')
    op.drop_index('ix_connection_oauth_state', table_name='connection')
    op.drop_index('ix_connection_person_id', table_name='connection')
    op.drop_table('connection')
