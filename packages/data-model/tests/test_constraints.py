"""Each rule of ADR 0003 is refused by the database itself, whatever code writes the row."""

import hashlib
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError

from next_step_data.models import (
    CountryRule,
    Deadline,
    IngestionRun,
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


def requirement(school_id, **overrides):
    row = {
        "school_id": school_id,
        "applicant_type": "international",
        "requirement_type": "minimum_score",
        "name": "TOEFL iBT",
        "language": "en",
        "status": "known",
        "minimum_score": 90,
        "academic_year": "2026-27",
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
        "valid_from": date(2026, 8, 1),
        "source_url": "https://www.ice.gov/sevis/employment",
        "fetched_at": FETCHED,
    }
    return row | overrides


def rent(**overrides):
    row = rule(
        topic="living_cost",
        item="rent",
        region="Boston",
        summary="A room near campus costs about $1,400 a month.",
        kind="amount",
        value_number=1400,
        unit="per_month",
        currency="USD",
    )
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
    row = requirement(school_id, minimum_score=None)
    refused(db, Requirement, row, "ck_requirement_minimum_score_has_value")


def test_fetching_a_requirement_again_updates_it(db, school_id):
    db.execute(insert(Requirement).values(**requirement(school_id)))
    refused(db, Requirement, requirement(school_id), "uq_requirement_one_row_per_source")
    again = upsert(Requirement).values(**requirement(school_id, minimum_score=100))
    db.execute(
        again.on_conflict_do_update(
            constraint="uq_requirement_one_row_per_source",
            set_={"minimum_score": again.excluded.minimum_score},
        )
    )
    assert db.execute(select(Requirement.minimum_score)).scalar_one() == 100


def test_each_applicant_type_has_its_own_requirement(db, school_id):
    for applicant_type in ("domestic", "international"):
        row = requirement(school_id, applicant_type=applicant_type)
        db.execute(insert(Requirement).values(**row))


def test_a_known_deadline_has_a_date_and_a_time_zone(db, school_id):
    row = deadline(school_id, time_zone=None)
    refused(db, Deadline, row, "ck_deadline_known_date_has_time_zone")


def test_a_rolling_deadline_has_no_single_date(db, school_id):
    row = deadline(school_id, round="rolling", due_on=None, time_zone=None)
    db.execute(insert(Deadline).values(**row))


def test_an_unknown_deadline_has_no_date(db, school_id):
    row = deadline(school_id, status="unknown")
    refused(db, Deadline, row, "ck_deadline_unknown_has_no_value")


def test_fetching_a_deadline_again_updates_it(db, school_id):
    db.execute(insert(Deadline).values(**deadline(school_id)))
    moved = deadline(school_id, due_on=date(2027, 2, 1))
    refused(db, Deadline, moved, "uq_deadline_one_row_per_source")
    again = upsert(Deadline).values(**moved)
    db.execute(
        again.on_conflict_do_update(
            constraint="uq_deadline_one_row_per_source", set_={"due_on": again.excluded.due_on}
        )
    )
    assert db.execute(select(Deadline.due_on)).scalar_one() == date(2027, 2, 1)


def test_a_school_can_run_the_same_round_twice(db, school_id):
    first = deadline(school_id, round="early_decision", due_on=date(2026, 11, 1))
    second = deadline(school_id, round="early_decision", round_number=2, due_on=date(2027, 1, 5))
    for row in (first, second):
        db.execute(insert(Deadline).values(**row))
    stored = db.execute(select(Deadline.round_number, Deadline.due_on).order_by(Deadline.due_on))
    assert [tuple(r) for r in stored] == [(1, date(2026, 11, 1)), (2, date(2027, 1, 5))]


def test_rounds_are_numbered_from_one(db, school_id):
    row = deadline(school_id, round_number=0)
    refused(db, Deadline, row, "ck_deadline_round_number_is_positive")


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
        item="rent",
        region="Boston",
        kind="amount",
        status="unknown",
        value_number=0,
        unit="per_month",
        currency="USD",
    )
    refused(db, CountryRule, row, "ck_country_rule_unknown_has_no_value")


def test_a_rent_needs_a_currency(db):
    row = rent(currency=None)
    refused(db, CountryRule, row, "ck_country_rule_amount_has_currency")


def test_a_rule_for_some_nationalities_lists_iso_codes(db):
    db.execute(insert(CountryRule).values(**rule(nationalities=["BJ", "SN"])))
    refused(db, CountryRule, rule(nationalities=["Benin"]), "ck_country_rule_nationalities_are_iso")


def test_a_nationality_list_has_no_empty_entry(db):
    # array_to_string() skips NULLs, so ["BJ", NULL] would otherwise read as "BJ".
    refused(
        db, CountryRule, rule(nationalities=["BJ", None]), "ck_country_rule_nationalities_are_iso"
    )


@pytest.mark.parametrize("listed", [["SN", "BJ"], ["BJ", "BJ"]], ids=["unsorted", "repeated"])
def test_the_same_nationalities_are_written_one_way(db, listed):
    # Otherwise [BJ, SN] and [SN, BJ] would be two different rules for the index below.
    row = rule(nationalities=listed)
    refused(db, CountryRule, row, "ck_country_rule_nationalities_are_sorted")


def test_a_country_rule_says_since_when_it_applies(db):
    refused(db, CountryRule, rule(valid_from=None), "not-null")


@pytest.mark.parametrize(
    "scope",
    [{}, {"region": "Boston"}, {"nationalities": ["BJ", "SN"]}],
    ids=["country-wide", "region", "nationalities"],
)
def test_only_one_rule_is_open_at_a_time(db, scope):
    db.execute(insert(CountryRule).values(**rule(**scope)))
    newer = rule(value_number=24, valid_from=date(2027, 1, 1), **scope)
    refused(db, CountryRule, newer, "uq_country_rule_one_open_rule")


def test_a_rule_that_changes_is_closed_then_replaced(db):
    db.execute(insert(CountryRule).values(**rule()))
    db.execute(update(CountryRule).values(valid_until=date(2026, 12, 31)))
    db.execute(insert(CountryRule).values(**rule(value_number=24, valid_from=date(2027, 1, 1))))
    in_force = select(CountryRule.value_number).where(CountryRule.valid_until.is_(None))
    assert db.execute(in_force).scalar_one() == 24


def test_rent_and_commute_are_two_open_rules(db):
    commute = rent(item="commute", value_number=90, summary="A monthly transit pass costs $90.")
    for row in (rent(), commute):
        db.execute(insert(CountryRule).values(**row))


def test_a_living_cost_says_what_it_pays_for(db):
    refused(db, CountryRule, rent(item=None), "ck_country_rule_living_cost_names_its_item")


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


# What the first ingestion job, College Scorecard, needs (#9).


@pytest.mark.parametrize(
    ("field", "kind", "value", "currency"),
    [
        ("sat_reading_25th_percentile", "number", 740, None),
        ("sat_reading_75th_percentile", "number", 780, None),
        ("sat_math_25th_percentile", "number", 760, None),
        ("sat_math_75th_percentile", "number", 800, None),
        ("tuition_and_fees", "amount", 64796, "USD"),
        ("completion_rate", "rate", 0.9708, None),
    ],
)
def test_scorecard_values_have_a_field(db, school_id, field, kind, value, currency):
    row = fact(school_id, field=field, kind=kind, value_number=value, currency=currency)
    db.execute(insert(SchoolFact).values(**row))


def test_a_school_has_a_place_on_the_map(db):
    row = {"name": "Example College", "country": "US", "region": "MA"}
    db.execute(insert(School).values(**row, latitude=42.374471, longitude=-71.118313))
    refused(db, School, row | {"latitude": 42.374471}, "ck_school_coordinates_come_together")
    swapped = row | {"latitude": -118.2, "longitude": 34.1}
    refused(db, School, swapped, "ck_school_coordinates_are_on_earth")


def run(**overrides):
    row = {"source": "college_scorecard", "started_at": FETCHED, "status": "running"}
    return row | overrides


def test_a_run_is_recorded_from_start_to_end(db):
    db.execute(insert(IngestionRun).values(**run()))
    db.execute(
        update(IngestionRun).values(
            status="succeeded", finished_at=FETCHED, schools_seen=2901, facts_written=21000
        )
    )
    assert db.execute(select(IngestionRun.schools_seen)).scalar_one() == 2901


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"status": "done", "finished_at": FETCHED}, "ck_ingestion_run_status_is_valid"),
        ({"status": "succeeded"}, "ck_ingestion_run_finished_when_not_running"),
        ({"finished_at": FETCHED}, "ck_ingestion_run_finished_when_not_running"),
        ({"status": "failed", "finished_at": FETCHED}, "ck_ingestion_run_failure_has_error"),
        ({"schools_seen": -1}, "ck_ingestion_run_counts_are_not_negative"),
    ],
    ids=["status", "not-finished", "still-running", "no-error", "negative"],
)
def test_a_run_that_makes_no_sense_is_refused(db, overrides, constraint):
    refused(db, IngestionRun, run(**overrides), constraint)


# Off-campus living costs, for schools without on-campus figures (#47).


@pytest.mark.parametrize("field", ["housing_off_campus", "other_living_costs_off_campus"])
def test_off_campus_living_costs_have_a_field(db, school_id, field):
    row = fact(school_id, field=field, value_number=20021, academic_year="2025-26")
    db.execute(insert(SchoolFact).values(**row))
    refused(db, SchoolFact, row | {"currency": None}, "ck_school_fact_amount_has_currency")
