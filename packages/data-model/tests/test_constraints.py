"""Each rule of ADR 0003 is refused by the database itself, whatever code writes the row."""

import hashlib
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError

from next_step_data.models import (
    CountryRule,
    Deadline,
    Requirement,
    School,
    SchoolFact,
    SourceChunk,
)

FETCHED = datetime(2026, 12, 10, tzinfo=UTC)
SOURCE = "https://collegescorecard.ed.gov/school/?100000"
PROVENANCE = {"source_url": SOURCE, "fetched_at": FETCHED}


@pytest.fixture
def school_id(db):
    return db.execute(
        insert(School).values(name="Example College", country="US").returning(School.id)
    ).scalar_one()


def fact(school_id, **overrides):
    row = {
        "school_id": school_id,
        "field": "tuition",
        "kind": "amount",
        "status": "known",
        "value_number": 18000,
        "currency": "USD",
        "academic_year": "2026-27",
        **PROVENANCE,
    }
    return row | overrides


def deadline(school_id, **overrides):
    row = {
        "school_id": school_id,
        "round": "regular",
        "status": "known",
        "due_on": date(2027, 1, 15),
        "time_zone": "America/New_York",
        "academic_year": "2027-28",
        **PROVENANCE,
    }
    return row | overrides


def chunk(**overrides):
    row = {
        "position": 0,
        "content": "International students must show they can pay for their first year.",
        "language": "en",
        **PROVENANCE,
    }
    return row | overrides


def rule(**overrides):
    row = {
        "country": "US",
        "topic": "work_during_study",
        "summary": "F-1 students may work on campus up to 20 hours a week while classes are on.",
        "summary_language": "en",
        "kind": "number",
        "status": "known",
        "value_number": 20,
        "unit": "hours_per_week",
        "source_url": "https://www.ice.gov/sevis/employment",
        "fetched_at": FETCHED,
    }
    return row | overrides


def refused(db, table, row, constraint):
    """The insert fails, and it fails on the named constraint."""
    savepoint = db.begin_nested()
    with pytest.raises(IntegrityError) as error:
        db.execute(insert(table).values(**row))
    savepoint.rollback()
    assert constraint in str(error.value)


# A value that is known, sourced and complete is accepted.


def test_a_complete_fact_is_stored(db, school_id):
    db.execute(insert(SchoolFact).values(**fact(school_id)))
    stored = db.execute(select(SchoolFact.value_number, SchoolFact.currency)).one()
    assert (stored.value_number, stored.currency) == (18000, "USD")


def test_an_unknown_fact_is_stored_without_a_value(db, school_id):
    row = fact(school_id, field="housing", status="unknown", value_number=None)
    db.execute(insert(SchoolFact).values(**row))
    assert db.execute(select(SchoolFact.value_number)).scalar_one() is None


# Every value carries its source, its fetch date and its year.


@pytest.mark.parametrize("missing", ["source_url", "fetched_at", "academic_year"])
def test_a_fact_without_provenance_is_refused(db, school_id, missing):
    refused(db, SchoolFact, fact(school_id, **{missing: None}), "not-null")


def test_a_source_must_be_a_web_address(db, school_id):
    row = fact(school_id, source_url="the school brochure")
    refused(db, SchoolFact, row, "ck_school_fact_source_url_is_http")


def test_an_academic_year_has_a_fixed_format(db, school_id):
    row = fact(school_id, academic_year="next year")
    refused(db, SchoolFact, row, "ck_school_fact_academic_year_format")


# Unknown is never zero.


def test_an_unknown_value_cannot_hold_a_zero(db, school_id):
    row = fact(school_id, field="housing", status="unknown", value_number=0)
    refused(db, SchoolFact, row, "ck_school_fact_unknown_has_no_value")


def test_a_known_value_cannot_be_empty(db, school_id):
    row = fact(school_id, value_number=None)
    refused(db, SchoolFact, row, "ck_school_fact_known_value_matches_kind")


# Every amount has a currency, every text a language.


def test_a_known_amount_needs_a_currency(db, school_id):
    refused(db, SchoolFact, fact(school_id, currency=None), "ck_school_fact_amount_has_currency")


def test_a_currency_is_an_iso_code(db, school_id):
    row = fact(school_id, currency="usd")
    refused(db, SchoolFact, row, "ck_school_fact_amount_has_currency")


def test_a_number_that_is_not_an_amount_has_no_currency(db, school_id):
    row = fact(school_id, field="sat_25th_percentile", kind="number", value_number=1200)
    refused(db, SchoolFact, row, "ck_school_fact_amount_has_currency")


def test_a_rate_stays_between_0_and_1(db, school_id):
    row = fact(school_id, field="admission_rate", kind="rate", value_number=45, currency=None)
    refused(db, SchoolFact, row, "ck_school_fact_rate_between_0_and_1")


def test_a_field_keeps_the_kind_it_was_declared_with(db, school_id):
    row = fact(school_id, field="admission_rate", value_number=0.4)
    refused(db, SchoolFact, row, "fk_school_fact_field_kind")


def test_an_undeclared_field_is_refused(db, school_id):
    refused(db, SchoolFact, fact(school_id, field="vibes"), "fk_school_fact_field_kind")


# Aid published for domestic students only is kept apart from aid for everyone.


def test_aid_for_domestic_students_is_a_separate_value(db, school_id):
    for applicant_type, amount in (("domestic", 9000), ("international", 0)):
        row = fact(school_id, field="aid", applicant_type=applicant_type, value_number=amount)
        db.execute(insert(SchoolFact).values(**row))
    stored = db.execute(
        select(SchoolFact.applicant_type, SchoolFact.value_number).order_by(
            SchoolFact.applicant_type
        )
    ).all()
    assert [tuple(r) for r in stored] == [("domestic", 9000), ("international", 0)]


def test_the_same_value_from_the_same_source_is_stored_once(db, school_id):
    db.execute(insert(SchoolFact).values(**fact(school_id)))
    refused(db, SchoolFact, fact(school_id), "uq_school_fact_one_value_per_source")


def test_deleting_a_school_deletes_its_facts(db, school_id):
    db.execute(insert(SchoolFact).values(**fact(school_id)))
    db.execute(School.__table__.delete().where(School.id == school_id))
    assert db.execute(select(SchoolFact)).first() is None


# Requirements and deadlines follow the same rules.


def test_a_minimum_score_needs_its_score_when_known(db, school_id):
    row = {
        "school_id": school_id,
        "applicant_type": "international",
        "requirement_type": "minimum_score",
        "name": "TOEFL iBT",
        "language": "en",
        "status": "known",
        "minimum_score": None,
        "academic_year": "2026-27",
        **PROVENANCE,
    }
    refused(db, Requirement, row, "ck_requirement_minimum_score_has_value")


def test_a_known_deadline_has_a_date_and_a_time_zone(db, school_id):
    row = deadline(school_id, time_zone=None)
    refused(db, Deadline, row, "ck_deadline_known_date_has_time_zone")


def test_a_rolling_deadline_has_no_single_date(db, school_id):
    row = deadline(school_id, round="rolling", due_on=None, time_zone=None)
    db.execute(insert(Deadline).values(**row))


def test_an_unknown_deadline_has_no_date(db, school_id):
    row = deadline(school_id, status="unknown")
    refused(db, Deadline, row, "ck_deadline_unknown_has_no_value")


# Per-country rules: visa, work, scholarships and living costs, each with a source.


def test_a_country_rule_with_its_number_is_stored(db):
    db.execute(insert(CountryRule).values(**rule()))
    assert db.execute(select(CountryRule.value_number)).scalar_one() == 20


def test_a_country_rule_can_have_no_number(db):
    row = rule(
        topic="study_visa",
        summary="An F-1 visa is needed to study full time in the United States.",
        kind=None,
        status=None,
        value_number=None,
        unit=None,
    )
    db.execute(insert(CountryRule).values(**row))


def test_a_rule_without_a_kind_cannot_hide_a_value(db):
    row = rule(kind=None, status=None)
    refused(db, CountryRule, row, "ck_country_rule_no_kind_means_no_value")


def test_a_country_rule_needs_a_source(db):
    refused(db, CountryRule, rule(source_url=None), "not-null")


def test_an_unknown_rent_is_not_zero(db):
    row = rule(
        topic="living_cost",
        region="Boston",
        kind="amount",
        status="unknown",
        value_number=0,
        unit="per_month",
        currency="USD",
    )
    refused(db, CountryRule, row, "ck_country_rule_unknown_has_no_value")


def test_a_rent_needs_a_currency(db):
    row = rule(topic="living_cost", kind="amount", value_number=1400, unit="per_month")
    refused(db, CountryRule, row, "ck_country_rule_amount_has_currency")


def test_a_rule_for_some_nationalities_lists_iso_codes(db):
    db.execute(insert(CountryRule).values(**rule(nationalities=["BJ", "SN"])))
    refused(db, CountryRule, rule(nationalities=["Benin"]), "ck_country_rule_nationalities_are_iso")


def test_a_nationality_list_has_no_empty_entry(db):
    # array_to_string() skips NULLs, so ["BJ", NULL] would otherwise read as "BJ".
    refused(
        db, CountryRule, rule(nationalities=["BJ", None]), "ck_country_rule_nationalities_are_iso"
    )


def test_a_rule_summary_has_a_language(db):
    refused(db, CountryRule, rule(summary_language="English"), "summary_language_format")


# Passages of official pages, kept to quote them when explaining a result.


@pytest.mark.parametrize(
    "content",
    [
        "International students must show they can pay for their first year.",
        "Frais de scolarité : 12 000 € par année d'études.",
        r"Save the form in C:\Users\you\Documents before sending it.",
        r"The ratio is \frac{admitted}{applied}.",
        r"\x4142",
    ],
    ids=["ascii", "accents", "windows-path", "latex", "hex-escape"],
)
def test_the_database_hashes_each_passage(db, content):
    db.execute(insert(SourceChunk).values(**chunk(content=content)))
    stored = db.execute(select(SourceChunk.content_hash)).scalar_one()
    assert stored == hashlib.sha256(content.encode()).digest()


def test_two_passages_that_differ_get_different_hashes(db):
    # Read as a bytea escape, the text \x4142 would be the bytes "AB".
    db.execute(insert(SourceChunk).values(**chunk(position=0, content="AB")))
    db.execute(insert(SourceChunk).values(**chunk(position=1, content=r"\x4142")))
    hashes = db.scalars(select(SourceChunk.content_hash).order_by(SourceChunk.position)).all()
    assert hashes[0] != hashes[1]


def test_a_passage_position_starts_at_zero(db):
    db.execute(insert(SourceChunk).values(**chunk(position=0)))
    refused(db, SourceChunk, chunk(position=-1), "ck_source_chunk_position_is_not_negative")


def test_a_page_is_cut_at_each_position_once(db):
    db.execute(insert(SourceChunk).values(**chunk()))
    refused(db, SourceChunk, chunk(), "uq_source_chunk_source_url_position")


def test_an_empty_passage_is_refused(db):
    refused(db, SourceChunk, chunk(content="  "), "ck_source_chunk_content_is_not_empty")


def test_a_vector_names_the_model_that_made_it(db):
    row = chunk(embedding=[0.1, 0.2, 0.3])
    refused(db, SourceChunk, row, "ck_source_chunk_embedding_names_its_model")


def test_a_chosen_model_gets_its_own_index(db):
    """Vectors of two sizes share the column; the partial index of one model finds its rows."""
    rows = [
        chunk(position=0, embedding=[1, 0, 0], embedding_model="small"),
        chunk(position=1, embedding=[0, 1, 0], embedding_model="small"),
        chunk(position=2, embedding=[1, 0, 0, 0], embedding_model="large"),
    ]
    db.execute(insert(SourceChunk), rows)
    db.execute(
        text(
            "CREATE INDEX ix_source_chunk_small ON catalog.source_chunk"
            " USING hnsw ((embedding::vector(3)) vector_cosine_ops)"
            " WHERE embedding_model = 'small'"
        )
    )
    db.execute(text("SET LOCAL enable_seqscan = off"))
    query = (
        "SELECT position FROM catalog.source_chunk WHERE embedding_model = 'small'"
        " ORDER BY embedding::vector(3) <=> '[0.9, 0.1, 0]' LIMIT 1"
    )
    plan = "\n".join(db.execute(text(f"EXPLAIN {query}")).scalars())
    assert "ix_source_chunk_small" in plan
    assert db.execute(text(query)).scalar_one() == 0
