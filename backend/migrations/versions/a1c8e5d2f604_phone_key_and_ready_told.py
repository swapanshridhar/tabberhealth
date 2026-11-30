"""phone_key: an upload-only key for an iPhone Shortcut; document.ready_told_at

Revision ID: a1c8e5d2f604
Revises: c9d4e2f1a706
Create Date: 2026-11-07 10:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'a1c8e5d2f604'
down_revision = 'c9d4e2f1a706'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'phone_key',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('token_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('account_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_phone_key_account_id', 'phone_key', ['account_id'])
    op.add_column('document', sa.Column('ready_told_at', sa.DateTime(timezone=True), nullable=True))
    # What's waiting already isn't news: the first message after upgrading shouldn't count it.
    op.execute("UPDATE document SET ready_told_at = now() WHERE status = 'review'")


def downgrade() -> None:
    op.drop_column('document', 'ready_told_at')
    op.drop_index('ix_phone_key_account_id', table_name='phone_key')
    op.drop_table('phone_key')
