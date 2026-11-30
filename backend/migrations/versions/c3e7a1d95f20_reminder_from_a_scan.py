"""A reminder knows which scan it came from, and its words are encrypted like other notes

Revision ID: c3e7a1d95f20
Revises: b5e1c7a39d24
Create Date: 2026-11-07 10:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from tabberhealth.ingest.imaging import MODALITIES, follow_up_date
from tabberhealth.sealed import PREFIX, seal, unseal

revision = 'c3e7a1d95f20'
down_revision = 'b5e1c7a39d24'
branch_labels = None
depends_on = None


def _link_existing() -> None:
    """Reminders made before this have only their words to go on: "<scan type> follow-up: <what the report said>"."""
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, person_id, text, due_on FROM reminder")).all()
    free = {r.id: r for r in rows}
    scans = []
    for s in bind.execute(sa.text("SELECT id, person_id, modality, studied_on, follow_up FROM imaging_study "
                                  "WHERE status = 'confirmed' AND follow_up IS NOT NULL")).all():
        said = unseal(s.follow_up)
        scans.append((s, f"{MODALITIES.get(s.modality, 'Scan')} follow-up: {said}"[:300], follow_up_date(said, s.studied_on)))

    def link(wanted) -> None:
        for s, words, due in scans:
            found = next((r for r in free.values() if r.person_id == s.person_id and r.text == words and wanted(r, due)), None)
            if found:
                bind.execute(sa.text("UPDATE reminder SET imaging_study_id = :s WHERE id = :id"), {"s": s.id, "id": found.id})
                del free[found.id]

    # The same words can be on two scans, so the date decides first. Then the words alone, as a scan's date may have been corrected since.
    link(lambda r, due: r.due_on == due)
    link(lambda r, due: True)


def _each_text(change) -> None:
    bind = op.get_bind()
    for row in bind.execute(sa.text("SELECT id, text FROM reminder")).all():
        new = change(row.text)
        if new != row.text:
            bind.execute(sa.text("UPDATE reminder SET text = :v WHERE id = :id"), {"v": new, "id": row.id})


def upgrade() -> None:
    op.add_column('reminder', sa.Column('imaging_study_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('imaging_study.id', ondelete='SET NULL'), nullable=True))
    op.create_index('ix_reminder_imaging_study_id', 'reminder', ['imaging_study_id'])
    op.alter_column('reminder', 'text', type_=sa.Text(), existing_type=sa.String(length=300), existing_nullable=False)
    _link_existing()
    _each_text(seal)


def downgrade() -> None:
    _each_text(lambda v: unseal(v) if v.startswith(PREFIX) else v)
    op.alter_column('reminder', 'text', type_=sa.String(length=300), existing_type=sa.Text(), existing_nullable=False)
    op.drop_index('ix_reminder_imaging_study_id', table_name='reminder')
    op.drop_column('reminder', 'imaging_study_id')
