"""Coverage and care: more of what a US insurance card prints, what was read off it, a person's own contact
details and pharmacy, and their care team (a primary care doctor and the others they see regularly), each a history.

Revision ID: c4e7a1d9f362
Revises: b8d2e5f1a374
Create Date: 2026-11-11 08:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'c4e7a1d9f362'
down_revision = 'b8d2e5f1a374'
branch_labels = None
depends_on = None

# All sealed: Text in the database, only ever encrypted (sealed.SealedText).
CARD = ("subscriber_name", "subscriber_id", "relation", "rx_bin", "rx_pcn", "rx_group", "payer_id",
        "copay_pcp", "copay_specialist", "copay_urgent", "copay_er", "provider_phone")
PERSON = ("home_address", "phone", "email", "pharmacy_name", "pharmacy_phone", "pharmacy_address")


def upgrade() -> None:
    op.add_column("paper", sa.Column("coverage", sa.String(20), nullable=True))
    for c in CARD:
        op.add_column("paper", sa.Column(c, sa.Text(), nullable=True))
    op.add_column("paper", sa.Column("read_fields", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("paper", sa.Column("details_checked_at", sa.DateTime(timezone=True), nullable=True))
    for c in PERSON:
        op.add_column("person", sa.Column(c, sa.Text(), nullable=True))
    op.create_table(
        "care_provider",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("person_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("person.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("practice", sa.Text(), nullable=True),
        sa.Column("specialty", sa.Text(), nullable=True),
        sa.Column("phone", sa.Text(), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("since", sa.Date(), nullable=True),
        sa.Column("until", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_care_provider_person_id", "care_provider", ["person_id"])


def downgrade() -> None:
    op.drop_index("ix_care_provider_person_id", table_name="care_provider")
    op.drop_table("care_provider")
    for c in reversed(PERSON):
        op.drop_column("person", c)
    op.drop_column("paper", "details_checked_at")
    op.drop_column("paper", "read_fields")
    for c in reversed(CARD):
        op.drop_column("paper", c)
    op.drop_column("paper", "coverage")
