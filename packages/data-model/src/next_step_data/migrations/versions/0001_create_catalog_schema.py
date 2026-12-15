"""Create the catalog schema: schools, facts with their sources, per-country rules and the
passages of official pages used for retrieval.

Revision ID: 0001
Revises:
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# The fields of phase 1, from College Scorecard and the cost formula in docs/architecture.md:
# yearly cost = tuition + required fees + housing + other living costs.
FACT_FIELDS = [
    {
        "name": "admission_rate",
        "kind": "rate",
        "unit": None,
        "description": "Share of applicants admitted, between 0 and 1.",
    },
    {
        "name": "sat_25th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "Combined SAT score of admitted students at the 25th percentile.",
    },
    {
        "name": "sat_75th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "Combined SAT score of admitted students at the 75th percentile.",
    },
    {
        "name": "act_25th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "ACT composite score of admitted students at the 25th percentile.",
    },
    {
        "name": "act_75th_percentile",
        "kind": "number",
        "unit": "score",
        "description": "ACT composite score of admitted students at the 75th percentile.",
    },
    {
        "name": "tuition",
        "kind": "amount",
        "unit": "per_year",
        "description": "Tuition for one academic year, for the applicant type of the row.",
    },
    {
        "name": "required_fees",
        "kind": "amount",
        "unit": "per_year",
        "description": "Fees every student must pay for one academic year.",
    },
    {
        "name": "housing",
        "kind": "amount",
        "unit": "per_year",
        "description": "Housing (room and board) for one academic year.",
    },
    {
        "name": "other_living_costs",
        "kind": "amount",
        "unit": "per_year",
        "description": "Books, transport and personal costs the school estimates for one year.",
    },
    {
        "name": "cost_of_attendance",
        "kind": "amount",
        "unit": "per_year",
        "description": "The total the school publishes. Never a substitute for a missing part.",
    },
    {
        "name": "aid",
        "kind": "amount",
        "unit": "per_year",
        "description": "Average aid the school publishes, for the applicant type of the row.",
    },
    {
        "name": "undergraduate_enrollment",
        "kind": "number",
        "unit": "students",
        "description": "Number of undergraduate students.",
    },
]

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS catalog")
    # Database-wide, so the downgrade leaves it for any other schema that uses it.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "country_rule",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("region", sa.Text(), nullable=True),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("nationalities", postgresql.ARRAY(sa.String(length=2)), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("summary_language", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("value_number", sa.Numeric(), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("country ~ '^[A-Z]{2}$'", name=op.f("ck_country_rule_country_is_iso")),
        sa.CheckConstraint(
            "kind IS NULL OR (CASE WHEN kind = 'amount' THEN (status <> 'known' OR currency IS NOT NULL) AND (currency IS NULL OR currency ~ '^[A-Z]{3}$') ELSE currency IS NULL END)",
            name=op.f("ck_country_rule_amount_has_currency"),
        ),
        sa.CheckConstraint(
            "kind IS NULL OR (CASE WHEN kind = 'text' THEN (status <> 'known' OR language IS NOT NULL) AND (language IS NULL OR language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$') ELSE language IS NULL END)",
            name=op.f("ck_country_rule_text_has_language"),
        ),
        sa.CheckConstraint(
            "kind IS NULL OR (kind <> 'rate' OR value_number IS NULL OR value_number BETWEEN 0 AND 1)",
            name=op.f("ck_country_rule_rate_between_0_and_1"),
        ),
        sa.CheckConstraint(
            "kind IN ('amount', 'number', 'rate', 'text')",
            name=op.f("ck_country_rule_kind_is_valid"),
        ),
        sa.CheckConstraint(
            "kind IS NULL OR (status <> 'known' OR (CASE WHEN kind = 'text' THEN value_text IS NOT NULL AND value_number IS NULL ELSE value_number IS NOT NULL AND value_text IS NULL END))",
            name=op.f("ck_country_rule_known_value_matches_kind"),
        ),
        sa.CheckConstraint(
            "status = 'known' OR (value_number IS NULL AND value_text IS NULL)",
            name=op.f("ck_country_rule_unknown_has_no_value"),
        ),
        sa.CheckConstraint(
            "status IN ('known', 'unknown')",
            name=op.f("ck_country_rule_status_is_valid"),
        ),
        sa.CheckConstraint(
            "nationalities IS NULL OR (cardinality(nationalities) > 0 AND array_position(nationalities, NULL) IS NULL AND array_to_string(nationalities, ',') ~ '^[A-Z]{2}(,[A-Z]{2})*$')",
            name=op.f("ck_country_rule_nationalities_are_iso"),
        ),
        sa.CheckConstraint(
            "source_url ~ '^https?://[^ ]+$'", name=op.f("ck_country_rule_source_url_is_http")
        ),
        sa.CheckConstraint(
            "summary_language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'",
            name=op.f("ck_country_rule_summary_language_format"),
        ),
        sa.CheckConstraint(
            "topic IN ('study_visa', 'work_during_study', 'post_study_work', 'scholarship_eligibility', 'living_cost')",
            name=op.f("ck_country_rule_topic_is_valid"),
        ),
        sa.CheckConstraint(
            "(kind IS NULL) = (status IS NULL) AND (kind IS NOT NULL OR (value_number IS NULL AND value_text IS NULL AND unit IS NULL AND currency IS NULL AND language IS NULL))",
            name=op.f("ck_country_rule_no_kind_means_no_value"),
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from",
            name=op.f("ck_country_rule_validity_is_ordered"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_country_rule")),
        schema="catalog",
    )
    op.create_index(
        "ix_country_rule_country_topic",
        "country_rule",
        ["country", "topic"],
        unique=False,
        schema="catalog",
    )
    fact_field = op.create_table(
        "fact_field",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('amount', 'number', 'rate', 'text')", name=op.f("ck_fact_field_kind_is_valid")
        ),
        sa.CheckConstraint("name ~ '^[a-z][a-z0-9_]*$'", name=op.f("ck_fact_field_name_is_slug")),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_fact_field")),
        sa.UniqueConstraint("name", "kind", name="uq_fact_field_name_kind"),
        schema="catalog",
    )
    op.create_table(
        "school",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("website", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("country ~ '^[A-Z]{2}$'", name=op.f("ck_school_country_is_iso")),
        sa.CheckConstraint(
            "website ~ '^https?://[^ ]+$'",
            name=op.f("ck_school_website_is_http"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school")),
        schema="catalog",
    )
    op.create_table(
        "deadline",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("round", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("time_zone", sa.Text(), nullable=True),
        sa.Column("academic_year", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "academic_year ~ '^[0-9]{4}(-[0-9]{2})?$'",
            name=op.f("ck_deadline_academic_year_format"),
        ),
        sa.CheckConstraint(
            "round IN ('early_decision', 'early_action', 'regular', 'rolling', 'other')",
            name=op.f("ck_deadline_round_is_valid"),
        ),
        sa.CheckConstraint(
            "source_url ~ '^https?://[^ ]+$'", name=op.f("ck_deadline_source_url_is_http")
        ),
        sa.CheckConstraint(
            "status = 'known' OR (due_on IS NULL)", name=op.f("ck_deadline_unknown_has_no_value")
        ),
        sa.CheckConstraint(
            "status = 'unknown' OR round = 'rolling' OR (due_on IS NOT NULL AND time_zone IS NOT NULL)",
            name=op.f("ck_deadline_known_date_has_time_zone"),
        ),
        sa.CheckConstraint(
            "status IN ('known', 'unknown')", name=op.f("ck_deadline_status_is_valid")
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["catalog.school.id"],
            name=op.f("fk_deadline_school_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deadline")),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_deadline_school_id"), "deadline", ["school_id"], unique=False, schema="catalog"
    )
    op.create_table(
        "requirement",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("applicant_type", sa.Text(), nullable=False),
        sa.Column("requirement_type", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("minimum_score", sa.Numeric(), nullable=True),
        sa.Column("academic_year", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "academic_year ~ '^[0-9]{4}(-[0-9]{2})?$'",
            name=op.f("ck_requirement_academic_year_format"),
        ),
        sa.CheckConstraint(
            "applicant_type IN ('any', 'domestic', 'international')",
            name=op.f("ck_requirement_applicant_type_is_valid"),
        ),
        sa.CheckConstraint(
            "language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'",
            name=op.f("ck_requirement_language_format"),
        ),
        sa.CheckConstraint(
            "requirement_type <> 'minimum_score' OR status = 'unknown' OR minimum_score IS NOT NULL",
            name=op.f("ck_requirement_minimum_score_has_value"),
        ),
        sa.CheckConstraint(
            "requirement_type IN ('test', 'document', 'minimum_score')",
            name=op.f("ck_requirement_requirement_type_is_valid"),
        ),
        sa.CheckConstraint(
            "source_url ~ '^https?://[^ ]+$'", name=op.f("ck_requirement_source_url_is_http")
        ),
        sa.CheckConstraint(
            "status = 'known' OR (minimum_score IS NULL)",
            name=op.f("ck_requirement_unknown_has_no_value"),
        ),
        sa.CheckConstraint(
            "status IN ('known', 'unknown')", name=op.f("ck_requirement_status_is_valid")
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["catalog.school.id"],
            name=op.f("fk_requirement_school_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_requirement")),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_requirement_school_id"),
        "requirement",
        ["school_id"],
        unique=False,
        schema="catalog",
    )
    op.create_table(
        "school_fact",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("applicant_type", sa.Text(), server_default="any", nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("value_number", sa.Numeric(), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column("academic_year", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "CASE WHEN kind = 'amount' THEN (status <> 'known' OR currency IS NOT NULL) AND (currency IS NULL OR currency ~ '^[A-Z]{3}$') ELSE currency IS NULL END",
            name=op.f("ck_school_fact_amount_has_currency"),
        ),
        sa.CheckConstraint(
            "CASE WHEN kind = 'text' THEN (status <> 'known' OR language IS NOT NULL) AND (language IS NULL OR language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$') ELSE language IS NULL END",
            name=op.f("ck_school_fact_text_has_language"),
        ),
        sa.CheckConstraint(
            "academic_year ~ '^[0-9]{4}(-[0-9]{2})?$'",
            name=op.f("ck_school_fact_academic_year_format"),
        ),
        sa.CheckConstraint(
            "applicant_type IN ('any', 'domestic', 'international')",
            name=op.f("ck_school_fact_applicant_type_is_valid"),
        ),
        sa.CheckConstraint(
            "kind <> 'rate' OR value_number IS NULL OR value_number BETWEEN 0 AND 1",
            name=op.f("ck_school_fact_rate_between_0_and_1"),
        ),
        sa.CheckConstraint(
            "kind IN ('amount', 'number', 'rate', 'text')",
            name=op.f("ck_school_fact_kind_is_valid"),
        ),
        sa.CheckConstraint(
            "source_url ~ '^https?://[^ ]+$'", name=op.f("ck_school_fact_source_url_is_http")
        ),
        sa.CheckConstraint(
            "status <> 'known' OR (CASE WHEN kind = 'text' THEN value_text IS NOT NULL AND value_number IS NULL ELSE value_number IS NOT NULL AND value_text IS NULL END)",
            name=op.f("ck_school_fact_known_value_matches_kind"),
        ),
        sa.CheckConstraint(
            "status = 'known' OR (value_number IS NULL AND value_text IS NULL)",
            name=op.f("ck_school_fact_unknown_has_no_value"),
        ),
        sa.CheckConstraint(
            "status IN ('known', 'unknown')", name=op.f("ck_school_fact_status_is_valid")
        ),
        sa.ForeignKeyConstraint(
            ["field", "kind"],
            ["catalog.fact_field.name", "catalog.fact_field.kind"],
            name="fk_school_fact_field_kind",
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["catalog.school.id"],
            name=op.f("fk_school_fact_school_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school_fact")),
        sa.UniqueConstraint(
            "field",
            "academic_year",
            "applicant_type",
            "school_id",
            "source_url",
            name="uq_school_fact_one_value_per_source",
        ),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_school_fact_school_id"),
        "school_fact",
        ["school_id"],
        unique=False,
        schema="catalog",
    )
    op.create_table(
        "school_identifier",
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "source ~ '^[a-z][a-z0-9_]*$'", name=op.f("ck_school_identifier_source_is_slug")
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["catalog.school.id"],
            name=op.f("fk_school_identifier_school_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("school_id", "source", name=op.f("pk_school_identifier")),
        sa.UniqueConstraint(
            "source", "external_id", name="uq_school_identifier_source_external_id"
        ),
        schema="catalog",
    )
    op.create_table(
        "source_chunk",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("school_id", sa.Integer(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column(
            "content_hash",
            sa.LargeBinary(),
            sa.Computed(r"sha256(decode(replace(content, '\', '\\'), 'escape'))"),
            nullable=False,
        ),
        sa.Column("embedding", Vector(), nullable=True),
        sa.Column("embedding_model", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "btrim(content) <> ''", name=op.f("ck_source_chunk_content_is_not_empty")
        ),
        sa.CheckConstraint(
            "(embedding IS NULL) = (embedding_model IS NULL)",
            name=op.f("ck_source_chunk_embedding_names_its_model"),
        ),
        sa.CheckConstraint(
            "language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'",
            name=op.f("ck_source_chunk_language_format"),
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_source_chunk_position_is_not_negative")),
        sa.CheckConstraint(
            "source_url ~ '^https?://[^ ]+$'", name=op.f("ck_source_chunk_source_url_is_http")
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["catalog.school.id"],
            name=op.f("fk_source_chunk_school_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_chunk")),
        sa.UniqueConstraint("source_url", "position", name="uq_source_chunk_source_url_position"),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_source_chunk_school_id"),
        "source_chunk",
        ["school_id"],
        unique=False,
        schema="catalog",
    )
    op.bulk_insert(fact_field, FACT_FIELDS)


def downgrade() -> None:
    # Dropping a table drops its indexes. The schema stays: it also holds Alembic's version table.
    for table in (
        "source_chunk",
        "school_identifier",
        "school_fact",
        "requirement",
        "deadline",
        "school",
        "fact_field",
        "country_rule",
    ):
        op.drop_table(table, schema="catalog")
