"""How long a hospital sign-in was allowed: when it was signed in, how long the person chose at the hospital's page, and
the day that ends, so Today can say before the access runs out.

Revision ID: e6b2d9a4c173
Revises: d1f4a7c2e985
Create Date: 2026-11-11 14:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'e6b2d9a4c173'
down_revision = 'd1f4a7c2e985'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("connection", sa.Column("signed_in_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("connection", sa.Column("access_lasts", sa.String(10), nullable=True))
    op.add_column("connection", sa.Column("access_until", sa.Date(), nullable=True))
    # The last sign-in that finished started when its sign-in did; one never signed in again dates from when it was made
    op.execute("UPDATE connection SET signed_in_at = COALESCE(oauth_started_at, created_at) WHERE status <> 'signing_in'")


def downgrade() -> None:
    op.drop_column("connection", "access_until")
    op.drop_column("connection", "access_lasts")
    op.drop_column("connection", "signed_in_at")
