"""What a device measured during a workout it brought in: its name for the activity, its strain score, average and
highest heart rate, energy, and minutes in each heart-rate zone. Workouts typed in have none of these.

Revision ID: b8e3f5a1c724
Revises: e6b2d9a4c173
Create Date: 2026-11-18 10:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'b8e3f5a1c724'
down_revision = 'e6b2d9a4c173'
branch_labels = None
depends_on = None

COLUMNS = (("activity", sa.String(60)), ("strain", sa.Float()), ("avg_hr", sa.Integer()), ("max_hr", sa.Integer()),
           ("energy", sa.Integer()), ("zone_minutes", sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")))


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("workout", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COLUMNS):
        op.drop_column("workout", name)
