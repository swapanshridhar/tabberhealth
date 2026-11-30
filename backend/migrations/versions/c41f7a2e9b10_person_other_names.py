"""person.other_names: other ways reports print the name

Revision ID: c41f7a2e9b10
Revises: bdd8cb84ae28
Create Date: 2026-11-04 03:10:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'c41f7a2e9b10'
down_revision = 'bdd8cb84ae28'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('person', sa.Column('other_names', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                      server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('person', 'other_names')
