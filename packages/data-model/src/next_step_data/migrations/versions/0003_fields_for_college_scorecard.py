"""Fields, coordinates and run log for the College Scorecard ingestion

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

FACT_FIELDS = [
    {
        "name": "sat_reading_25th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "SAT Evidence-Based Reading and Writing score at the 25th percentile.",
    },
    {
        "name": "sat_reading_75th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "SAT Evidence-Based Reading and Writing score at the 75th percentile.",
    },
    {
        "name": "sat_math_25th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "SAT Math score at the 25th percentile.",
    },
    {
        "name": "sat_math_75th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "SAT Math score at the 75th percentile.",
    },
    {
        "name": "tuition_and_fees",
        "kind": "amount",
        "unit": "per_year",
        "description": "Tuition and required fees, when the source publishes them as one amount. It replaces tuition and required_fees in a total, and is never added to them. When a school charges by residency, the out-of-state amount is the international one and the in-state amount is the domestic one.",
    },
    {
        "name": "completion_rate",
        "kind": "rate",
        "unit": None,
        "description": "Share of first-time, full-time students who finish within 150% of the normal time. Its academic year is the one the cohort started in, not the year the rate was published or fetched.",
    },
]

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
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
    op.add_column("school", sa.Column("region", sa.Text(), nullable=True), schema="catalog")
    op.add_column("school", sa.Column("latitude", sa.Double(), nullable=True), schema="catalog")
    op.add_column("school", sa.Column("longitude", sa.Double(), nullable=True), schema="catalog")
    op.create_check_constraint(
        op.f("ck_school_coordinates_come_together"),
        "school",
        "(latitude IS NULL) = (longitude IS NULL)",
        schema="catalog",
    )
    op.create_check_constraint(
        op.f("ck_school_coordinates_are_on_earth"),
        "school",
        "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
        schema="catalog",
    )
    op.create_table(
        "ingestion_run",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("schools_seen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("facts_written", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(status = 'failed') = (error IS NOT NULL)",
            name=op.f("ck_ingestion_run_failure_has_error"),
        ),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)",
            name=op.f("ck_ingestion_run_finished_when_not_running"),
        ),
        sa.CheckConstraint(
            "schools_seen >= 0 AND facts_written >= 0",
            name=op.f("ck_ingestion_run_counts_are_not_negative"),
        ),
        sa.CheckConstraint(
            "source ~ '^[a-z][a-z0-9_]*$'", name=op.f("ck_ingestion_run_source_is_slug")
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')",
            name=op.f("ck_ingestion_run_status_is_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_run")),
        schema="catalog",
    )
    op.create_index(
        "ix_ingestion_run_source_started_at",
        "ingestion_run",
        ["source", "started_at"],
        unique=False,
        schema="catalog",
    )


def downgrade() -> None:
    # Refused by the foreign key while facts still use these fields: no data is dropped silently.
    names = ", ".join(f"'{field['name']}'" for field in FACT_FIELDS)
    op.execute(f"DELETE FROM catalog.fact_field WHERE name IN ({names})")
    op.drop_table("ingestion_run", schema="catalog")
    for name in ("coordinates_are_on_earth", "coordinates_come_together"):
        op.drop_constraint(op.f(f"ck_school_{name}"), "school", schema="catalog")
    for column in ("longitude", "latitude", "region"):
        op.drop_column("school", column, schema="catalog")
