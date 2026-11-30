"""document.person_hint: why a report isn't a plain match, and who it looks like

Revision ID: e7d2b6a19c34
Revises: c41f7a2e9b10
Create Date: 2026-11-04 14:20:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'e7d2b6a19c34'
down_revision = 'c41f7a2e9b10'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('person_hint', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                        nullable=True))


def downgrade() -> None:
    op.drop_column('document', 'person_hint')
