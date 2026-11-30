"""Direct and indirect bilirubin results that were filed as total bilirubin move to their own tests

Revision ID: d8a3f6b1c052
Revises: c7e4a2f6d183
Create Date: 2026-11-10 18:00:00
"""
from alembic import op

revision = 'd8a3f6b1c052'
down_revision = 'c7e4a2f6d183'
branch_labels = None
depends_on = None

# The value and whether anyone confirmed it are left alone. A flag worked out from total bilirubin's typical range goes
# with it: only a range printed with the result can judge these. "indirect" first, as a whole word, then "direct".
REFILE = [
    f"""UPDATE lab_result SET analyte = '{slug}', flag = CASE WHEN ref_low IS NULL AND ref_high IS NULL THEN NULL ELSE flag END
        WHERE analyte = 'bilirubin_total' AND printed_name ~* '\\m({words})\\M' AND printed_name !~* '\\mtotal\\M'"""
    for slug, words in (('bilirubin_indirect', 'indirect|unconjugated'), ('bilirubin_direct', 'direct|conjugated'))
]


def upgrade() -> None:
    for sql in REFILE:
        op.execute(sql)


def downgrade() -> None:
    pass  # they were wrong before, and which ones can't be told apart from results filed correctly since
