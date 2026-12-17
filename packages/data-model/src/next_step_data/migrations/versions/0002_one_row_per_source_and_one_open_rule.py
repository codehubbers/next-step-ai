"""One row per source for requirements and deadlines, one open rule per country and topic

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_requirement_one_row_per_source",
        "requirement",
        [
            "school_id",
            "academic_year",
            "applicant_type",
            "requirement_type",
            "name",
            "language",
            "source_url",
        ],
        schema="catalog",
    )
    op.add_column(
        "deadline",
        sa.Column("round_number", sa.Integer(), server_default="1", nullable=False),
        schema="catalog",
    )
    op.create_check_constraint(
        op.f("ck_deadline_round_number_is_positive"),
        "deadline",
        "round_number >= 1",
        schema="catalog",
    )
    op.create_unique_constraint(
        "uq_deadline_one_row_per_source",
        "deadline",
        ["school_id", "academic_year", "round", "round_number", "source_url"],
        schema="catalog",
    )
    op.add_column("country_rule", sa.Column("item", sa.Text(), nullable=True), schema="catalog")
    # Fails on a rule without a start date rather than inventing one: no country is loaded yet.
    op.alter_column("country_rule", "valid_from", nullable=False, schema="catalog")
    op.create_check_constraint(
        op.f("ck_country_rule_item_is_slug"),
        "country_rule",
        "item ~ '^[a-z][a-z0-9_]*$'",
        schema="catalog",
    )
    op.create_check_constraint(
        op.f("ck_country_rule_living_cost_names_its_item"),
        "country_rule",
        "topic <> 'living_cost' OR item IS NOT NULL",
        schema="catalog",
    )
    op.create_check_constraint(
        op.f("ck_country_rule_nationalities_are_sorted"),
        "country_rule",
        r"nationalities IS NULL OR (nationalities = array_sort(nationalities) AND array_to_string(nationalities, ',') !~ '([A-Z]{2}),\1')",
        schema="catalog",
    )
    op.create_index(
        "uq_country_rule_one_open_rule",
        "country_rule",
        ["country", "topic", "item", "region", "nationalities"],
        unique=True,
        schema="catalog",
        postgresql_where=sa.text("valid_until IS NULL"),
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.drop_index("uq_country_rule_one_open_rule", table_name="country_rule", schema="catalog")
    for name in ("nationalities_are_sorted", "living_cost_names_its_item"):
        op.drop_constraint(op.f(f"ck_country_rule_{name}"), "country_rule", schema="catalog")
    op.alter_column("country_rule", "valid_from", nullable=True, schema="catalog")
    op.drop_column("country_rule", "item", schema="catalog")
    op.drop_constraint("uq_deadline_one_row_per_source", "deadline", schema="catalog")
    op.drop_column("deadline", "round_number", schema="catalog")
    op.drop_constraint("uq_requirement_one_row_per_source", "requirement", schema="catalog")
