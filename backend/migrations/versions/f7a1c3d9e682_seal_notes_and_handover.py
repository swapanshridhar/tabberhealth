"""Encrypt notes people write, and offers to hand a record over

Revision ID: f7a1c3d9e682
Revises: e3c8f1a6b250
Create Date: 2026-11-06 17:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from tabberhealth.sealed import PREFIX, seal, unseal

revision = 'f7a1c3d9e682'
down_revision = 'e3c8f1a6b250'
branch_labels = None
depends_on = None

NOTES = (("journal", "text"), ("checkin", "note"), ("period", "note"), ("visit", "notes"), ("question", "text"))


def _each_note(change) -> None:
    bind = op.get_bind()
    for table, column in NOTES:
        rows = bind.execute(sa.text(f'SELECT id, "{column}" AS v FROM "{table}" WHERE "{column}" IS NOT NULL')).all()
        for row in rows:
            new = change(row.v)
            if new != row.v:
                bind.execute(sa.text(f'UPDATE "{table}" SET "{column}" = :v WHERE id = :id'), {"v": new, "id": row.id})


def upgrade() -> None:
    op.add_column('person', sa.Column('handover_to', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True))
    op.add_column('person', sa.Column('handover_from', postgresql.UUID(as_uuid=True), sa.ForeignKey('account.id', ondelete='SET NULL'), nullable=True))
    _each_note(seal)


def downgrade() -> None:
    _each_note(lambda v: unseal(v) if v.startswith(PREFIX) else v)
    op.drop_column('person', 'handover_from')
    op.drop_column('person', 'handover_to')
