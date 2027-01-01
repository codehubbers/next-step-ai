"""Off-campus housing and living costs, for schools without on-campus figures

Revision ID: 0004
Revises: 0003
Create Date: 2027-01-01

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Separate fields rather than a column on school_fact (#45, #47): the field name says the value
# is an off-campus estimate, so only these two rows change and every other fact stays as it is.
FACT_FIELDS = [
    {
        "name": "housing_off_campus",
        "kind": "amount",
        "unit": "per_year",
        "description": "Housing (room and board) off campus for one academic year, as the school estimates it. Used only when the on-campus pair (housing and other_living_costs) is incomplete and this pair is complete; it then replaces both on-campus parts, is always shown as an off-campus estimate, and is never mixed with them in one total.",
    },
    {
        "name": "other_living_costs_off_campus",
        "kind": "amount",
        "unit": "per_year",
        "description": "Books, transport and personal costs the school estimates for a student living off campus, for one year. Used under the same rule as housing_off_campus.",
    },
]

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.bulk_insert(
        sa.table(
            "fact_field",
            *(sa.column(name, sa.Text()) for name in ("name", "kind", "unit", "description")),
            schema="catalog",
        ),
        FACT_FIELDS,
    )


def downgrade() -> None:
    # Refused by the foreign key while facts still use these fields: no data is dropped silently.
    names = ", ".join(f"'{field['name']}'" for field in FACT_FIELDS)
    op.execute(f"DELETE FROM catalog.fact_field WHERE name IN ({names})")
