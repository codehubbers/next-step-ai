"""Tables of the `catalog` schema: what we know about schools and countries, and where it came from.

The rules of ADR 0003 are written as database constraints, not only as Python checks, so that
an ingestion job, a migration or a hand-written SQL fix can't store a value without its source,
or turn a missing value into a zero.

A rule shared by several tables is written once, as a column factory or a mixin, and keeps the
same constraint name in each table (`ck_<table>_<rule>`).
"""

from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedColumn, mapped_column

SCHEMA = "catalog"

# Constraint names are fixed so that migrations and error messages stay readable.
NAMING = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}

# Formats checked by the database. Kept loose on purpose: they catch typos and swapped columns,
# not every invalid code.
COUNTRY = "^[A-Z]{2}$"  # ISO 3166-1 alpha-2
CURRENCY = "^[A-Z]{3}$"  # ISO 4217
LANGUAGE = "^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$"  # BCP 47, such as en, fr or pt-BR
HTTP_URL = "^https?://[^ ]+$"
ACADEMIC_YEAR = "^[0-9]{4}(-[0-9]{2})?$"  # 2026-27, or 2027 where the year is a calendar year
SLUG = "^[a-z][a-z0-9_]*$"
# SQL literals with standard_conforming_strings (the default): '\' is one backslash.
CONTENT_HASH = r"sha256(decode(replace(content, '\', '\\'), 'escape'))"

STATUSES = ("known", "unknown")
KINDS = ("amount", "number", "rate", "text")
APPLICANT_TYPES = ("any", "domestic", "international")
RUN_STATUSES = ("running", "succeeded", "failed")

# Column order in the tables built from the mixins: the id, the school, the row's own columns,
# then its provenance.
FIRST, KEY, LAST = -2, -1, 1


def _one_of(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _matches(column: str, pattern: str) -> str:
    return f"{column} ~ '{pattern}'"


# Columns that carry the same rule in several tables. A CHECK passes when its expression is NULL,
# so one factory serves both the NOT NULL and the nullable column: the annotation decides.
# The rule rides in the column's `info` and Base turns it into a table constraint (see Base).


def _checked(rule: str, sql: str, *args, **kwargs) -> MappedColumn:
    return mapped_column(*args, info={"check": (rule, sql)}, **kwargs)


def _country() -> MappedColumn:
    return _checked("country_is_iso", _matches("country", COUNTRY), String(2))


def _language(column: str) -> MappedColumn:
    return _checked(f"{column}_format", _matches(column, LANGUAGE), Text)


def _slug(column: str, **kwargs) -> MappedColumn:
    return _checked(f"{column}_is_slug", _matches(column, SLUG), Text, **kwargs)


def _kind() -> MappedColumn:
    return _checked("kind_is_valid", _one_of("kind", KINDS), Text)


def _status() -> MappedColumn:
    return _checked("status_is_valid", _one_of("status", STATUSES), Text)


def _applicant_type(**kwargs) -> MappedColumn:
    rule = _one_of("applicant_type", APPLICANT_TYPES)
    return _checked("applicant_type_is_valid", rule, Text, **kwargs)


def _unknown_has_no_value(*columns: str) -> CheckConstraint:
    """An unknown value holds nothing, so a query that forgets the status can't read a 0."""
    empty = " AND ".join(f"{column} IS NULL" for column in columns)
    return CheckConstraint(f"status = 'known' OR ({empty})", name="unknown_has_no_value")


def _value_rules(optional: bool = False) -> tuple[CheckConstraint, ...]:
    """Unknown is never zero, every amount has a currency and every text a language (ADR 0003).

    A value is either `known`, with exactly one of `value_number` or `value_text` depending on
    its kind, or `unknown`, with neither.

    With `optional`, the row may have no value at all (`kind` and `status` both NULL). The NULL
    cases are spelled out rather than left to three-valued logic.
    """
    rules = [
        (
            "known_value_matches_kind",
            "status <> 'known' OR (CASE WHEN kind = 'text'"
            " THEN value_text IS NOT NULL AND value_number IS NULL"
            " ELSE value_number IS NOT NULL AND value_text IS NULL END)",
        ),
        (
            "amount_has_currency",
            "CASE WHEN kind = 'amount'"
            " THEN (status <> 'known' OR currency IS NOT NULL)"
            f" AND (currency IS NULL OR {_matches('currency', CURRENCY)})"
            " ELSE currency IS NULL END",
        ),
        (
            "text_has_language",
            "CASE WHEN kind = 'text'"
            " THEN (status <> 'known' OR language IS NOT NULL)"
            f" AND (language IS NULL OR {_matches('language', LANGUAGE)})"
            " ELSE language IS NULL END",
        ),
        (
            "rate_between_0_and_1",
            "kind <> 'rate' OR value_number IS NULL OR value_number BETWEEN 0 AND 1",
        ),
    ]
    checks = [
        _unknown_has_no_value("value_number", "value_text"),
        *(
            CheckConstraint(f"kind IS NULL OR ({sql})" if optional else sql, name=name)
            for name, sql in rules
        ),
    ]
    if optional:
        checks.append(
            CheckConstraint(
                "(kind IS NULL) = (status IS NULL) AND (kind IS NOT NULL OR (value_number IS NULL"
                " AND value_text IS NULL AND unit IS NULL AND currency IS NULL"
                " AND language IS NULL))",
                name="no_kind_means_no_value",
            )
        )
    return tuple(checks)


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA, naming_convention=NAMING)

    def __init_subclass__(cls, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        # Table-level, not column-level: Alembic's autogenerate leaves column-level CHECK
        # constraints out of the migrations it writes, without a warning.
        for column in cls.__table__.columns:
            if check := column.info.get("check"):
                rule, sql = check
                cls.__table__.append_constraint(CheckConstraint(sql, name=rule))


class Sourced:
    """A row taken from a published page: it says where and when, both NOT NULL (ADR 0003)."""

    id: Mapped[int] = mapped_column(Identity(), primary_key=True, sort_order=FIRST)
    source_url: Mapped[str] = _checked(
        "source_url_is_http", _matches("source_url", HTTP_URL), Text, sort_order=LAST
    )
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), sort_order=LAST)


class SchoolValue(Sourced):
    """Something a school publishes for one academic year."""

    school_id: Mapped[int] = mapped_column(
        ForeignKey("school.id", ondelete="CASCADE"), index=True, sort_order=KEY
    )
    academic_year: Mapped[str] = _checked(
        "academic_year_format", _matches("academic_year", ACADEMIC_YEAR), Text, sort_order=LAST
    )


class School(Base):
    """A school, in one country, under the identifiers each source gives it."""

    __tablename__ = "school"
    __table_args__ = (
        CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)", name="coordinates_come_together"
        ),
        CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
            name="coordinates_are_on_earth",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = _country()
    region: Mapped[str | None] = mapped_column(Text)  # state or province, such as MA
    city: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    website: Mapped[str | None] = _checked("website_is_http", _matches("website", HTTP_URL), Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchoolIdentifier(Base):
    """The id a source uses for a school, such as the College Scorecard unit id."""

    __tablename__ = "school_identifier"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_school_identifier_source_external_id"),
    )

    school_id: Mapped[int] = mapped_column(
        ForeignKey("school.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = _slug("source", primary_key=True)
    external_id: Mapped[str] = mapped_column(Text)


class FactField(Base):
    """The fields a fact can have. A new field is a migration, reviewed like code."""

    __tablename__ = "fact_field"
    # Target of the (field, kind) foreign key of school_fact.
    __table_args__ = (UniqueConstraint("name", "kind", name="uq_fact_field_name_kind"),)

    name: Mapped[str] = _slug("name", primary_key=True)
    kind: Mapped[str] = _kind()
    unit: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)


class SchoolFact(SchoolValue, Base):
    """One value about a school, for one academic year, from one source.

    Facts are rows rather than columns on `school` so that each number carries its own source,
    date and year, and can be missing without being zero (ADR 0003).
    """

    __tablename__ = "school_fact"
    __table_args__ = (
        # The kind is copied from fact_field and checked against it, so the value rules below
        # can be plain CHECK constraints on this row.
        ForeignKeyConstraint(
            ["field", "kind"],
            ["fact_field.name", "fact_field.kind"],
            name="fk_school_fact_field_kind",
        ),
        # Led by field and year, its index also serves the matching rules, which read one field
        # for every school ("admission_rate in 2026-27"). Reads by school use the school_id index.
        UniqueConstraint(
            "field",
            "academic_year",
            "applicant_type",
            "school_id",
            "source_url",
            name="uq_school_fact_one_value_per_source",
        ),
        *_value_rules(),
    )

    field: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = _kind()
    # Aid published for domestic students only must never lower an international student's
    # cost (second test case in the architecture).
    applicant_type: Mapped[str] = _applicant_type(server_default="any")
    status: Mapped[str] = _status()
    value_number: Mapped[float | None] = mapped_column(Numeric)
    value_text: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(String(3))
    language: Mapped[str | None] = mapped_column(Text)


class Requirement(SchoolValue, Base):
    """A test, a document or a minimum score a school asks for, per applicant type."""

    __tablename__ = "requirement"
    __table_args__ = (
        CheckConstraint(
            _one_of("requirement_type", ("test", "document", "minimum_score")),
            name="requirement_type_is_valid",
        ),
        UniqueConstraint(
            "school_id",
            "academic_year",
            "applicant_type",
            "requirement_type",
            "name",
            "language",
            "source_url",
            name="uq_requirement_one_row_per_source",
        ),
        _unknown_has_no_value("minimum_score"),
        CheckConstraint(
            "requirement_type <> 'minimum_score' OR status = 'unknown'"
            " OR minimum_score IS NOT NULL",
            name="minimum_score_has_value",
        ),
    )

    applicant_type: Mapped[str] = _applicant_type()
    requirement_type: Mapped[str] = mapped_column(Text)
    # What the student reads, such as "TOEFL iBT" or "Certified translation of transcripts".
    name: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = _language("language")
    status: Mapped[str] = _status()
    minimum_score: Mapped[float | None] = mapped_column(Numeric)


class Deadline(SchoolValue, Base):
    """An application round and its date, in the school's time zone."""

    __tablename__ = "deadline"
    __table_args__ = (
        CheckConstraint(
            _one_of("round", ("early_decision", "early_action", "regular", "rolling", "other")),
            name="round_is_valid",
        ),
        CheckConstraint("round_number >= 1", name="round_number_is_positive"),
        # Without the date: when a school moves a deadline, the row is updated, not doubled.
        UniqueConstraint(
            "school_id",
            "academic_year",
            "round",
            "round_number",
            "source_url",
            name="uq_deadline_one_row_per_source",
        ),
        _unknown_has_no_value("due_on"),
        # A rolling round has no single date; every other known round has one, with its zone.
        CheckConstraint(
            "status = 'unknown' OR round = 'rolling'"
            " OR (due_on IS NOT NULL AND time_zone IS NOT NULL)",
            name="known_date_has_time_zone",
        ),
    )

    round: Mapped[str] = mapped_column(Text)
    # 2 for the second round of the same kind, such as Early Decision II.
    round_number: Mapped[int] = mapped_column(Integer, server_default="1")
    status: Mapped[str] = _status()
    due_on: Mapped[date | None] = mapped_column(Date)
    time_zone: Mapped[str | None] = mapped_column(Text)  # IANA name, such as America/New_York


class CountryRule(Sourced, Base):
    """What a country's rules mean for an international student, with the official source.

    Visa, work rights while studying, work after graduation, scholarship eligibility and living
    costs (rent, commute) all change what a school really costs and whether a student can go.
    """

    __tablename__ = "country_rule"
    __table_args__ = (
        CheckConstraint(
            _one_of(
                "topic",
                (
                    "study_visa",
                    "work_during_study",
                    "post_study_work",
                    "scholarship_eligibility",
                    "living_cost",
                ),
            ),
            name="topic_is_valid",
        ),
        # NULL means every international student; otherwise the ISO codes the rule applies to.
        CheckConstraint(
            "nationalities IS NULL OR (cardinality(nationalities) > 0"
            " AND array_position(nationalities, NULL) IS NULL"
            " AND array_to_string(nationalities, ',') ~ '^[A-Z]{2}(,[A-Z]{2})*$')",
            name="nationalities_are_iso",
        ),
        # One way to write a list, so that the index below compares lists and not their order.
        CheckConstraint(
            "nationalities IS NULL OR (nationalities = array_sort(nationalities)"
            r" AND array_to_string(nationalities, ',') !~ '([A-Z]{2}),\1')",
            name="nationalities_are_sorted",
        ),
        CheckConstraint(
            "topic <> 'living_cost' OR item IS NOT NULL", name="living_cost_names_its_item"
        ),
        CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from",
            name="validity_is_ordered",
        ),
        Index("ix_country_rule_country_topic", "country", "topic"),
        # The rule in force has no `valid_until`, and there is only one: NULLS NOT DISTINCT makes
        # two country-wide rules, or two rules for every nationality, count as the same scope.
        Index(
            "uq_country_rule_one_open_rule",
            "country",
            "topic",
            "item",
            "region",
            "nationalities",
            unique=True,
            postgresql_where=text("valid_until IS NULL"),
            postgresql_nulls_not_distinct=True,
        ),
        *_value_rules(optional=True),
    )

    country: Mapped[str] = _country()
    # A city or state when the rule or cost is local, such as rent in London.
    region: Mapped[str | None] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(Text)
    # What the rule is about when a topic has several, such as rent and commute in living_cost.
    item: Mapped[str | None] = _slug("item")
    nationalities: Mapped[list[str] | None] = mapped_column(ARRAY(String(2)))
    # The rule in one or two sentences, as the student reads it.
    summary: Mapped[str] = mapped_column(Text)
    summary_language: Mapped[str] = _language("summary_language")
    # The number behind the rule, when there is one: hours of work per week, months of
    # post-study work, a monthly rent. A rule with nothing to count has no kind and no status.
    kind: Mapped[str | None] = _kind()
    status: Mapped[str | None] = _status()
    value_number: Mapped[float | None] = mapped_column(Numeric)
    value_text: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(String(3))
    language: Mapped[str | None] = mapped_column(Text)
    # The day we first read the rule, when the source doesn't say since when it applies.
    valid_from: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)


class SourceChunk(Sourced, Base):
    """A passage of an official page, kept so that an explanation can quote it (retrieval).

    The embedding has no fixed size because the model isn't chosen yet (ADR 0007). Each row names
    the model that produced its vector, so two models can coexist during a switch. pgvector only
    indexes vectors of one size, so each model gets its own partial index once it is chosen:
    `CREATE INDEX ... USING hnsw ((embedding::vector(N)) vector_cosine_ops)
    WHERE embedding_model = '...'`.
    """

    __tablename__ = "source_chunk"
    __table_args__ = (
        # A page is cut into numbered passages; fetching it again replaces them in place.
        UniqueConstraint("source_url", "position", name="uq_source_chunk_source_url_position"),
        CheckConstraint("position >= 0", name="position_is_not_negative"),
        CheckConstraint("btrim(content) <> ''", name="content_is_not_empty"),
        CheckConstraint(
            "(embedding IS NULL) = (embedding_model IS NULL)", name="embedding_names_its_model"
        ),
    )

    # NULL when the page isn't about one school, such as a visa page.
    school_id: Mapped[int | None] = mapped_column(
        ForeignKey("school.id", ondelete="CASCADE"), index=True, sort_order=KEY
    )
    position: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = _language("language")
    # Computed by the database, so the worker re-embeds a passage only when its text changed.
    # The hash is over the UTF-8 bytes of the text, so it matches sha256(content.encode()) in
    # Python. A plain `content::bytea` cast would read backslashes as bytea escapes: C:\Users
    # would fail and the text \x4142 would hash like "AB". Doubling each backslash and then
    # decoding with 'escape' gives back the exact bytes, and both functions are immutable, which
    # a generated column requires (convert_to() is only stable).
    content_hash: Mapped[bytes] = mapped_column(LargeBinary, Computed(CONTENT_HASH))
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    embedding_model: Mapped[str | None] = mapped_column(Text)


class IngestionRun(Base):
    """One run of an ingestion job, kept when it fails too, so a gap in the data has a reason."""

    __tablename__ = "ingestion_run"
    __table_args__ = (
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)", name="finished_when_not_running"
        ),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="failure_has_error"),
        CheckConstraint("schools_seen >= 0 AND facts_written >= 0", name="counts_are_not_negative"),
        Index("ix_ingestion_run_source_started_at", "source", "started_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    source: Mapped[str] = _slug("source")
    status: Mapped[str] = _checked("status_is_valid", _one_of("status", RUN_STATUSES), Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    schools_seen: Mapped[int] = mapped_column(Integer, server_default="0")
    facts_written: Mapped[int] = mapped_column(Integer, server_default="0")
    # What went wrong. Never an API key: send it in a header, since an HTTP error quotes the URL.
    error: Mapped[str | None] = mapped_column(Text)
