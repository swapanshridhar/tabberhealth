"""problem: what went wrong with the install, for Settings -> Health

Revision ID: f3a9c0d27b51
Revises: e7d2b6a19c34
Create Date: 2026-11-05 09:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'f3a9c0d27b51'
down_revision = 'e7d2b6a19c34'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'problem',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('first_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('last_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_problem_kind', 'problem', ['kind'])
    op.create_index('ix_problem_last_at', 'problem', ['last_at'])


def downgrade() -> None:
    op.drop_table('problem')
