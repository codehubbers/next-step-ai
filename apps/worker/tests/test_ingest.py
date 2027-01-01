"""Job behaviour: idempotency, provenance, derived staleness, disappeared values, cost type."""

import datetime as dt

import pytest
from next_step_data.models import IngestionRun, School, SchoolFact, SchoolIdentifier
from sqlalchemy import func, select

from worker.ingest import (
    _scrub_error,
    current_cycle_year,
    is_stale,
    run_ingestion,
    stale_threshold,
)
from worker.scorecard import ANY, DOMESTIC, INTERNATIONAL, SOURCE_NAME, map_record

from .conftest import SAMPLE_PAYLOAD

SOURCE_URL = "https://api.data.gov/ed/collegescorecard/v1/schools"
# December 2026: the running cycle is 2026. Fall 2024 values are already older
# than one cycle (threshold 2025), so is_stale() is true for them.
CYCLE_YEAR = 2026


def _run(session, records):
    return run_ingestion(session, records, source_url=SOURCE_URL)


def _fact_value(session, field, applicant_type=ANY, school_id=None, status="known"):
    q = select(SchoolFact).where(SchoolFact.field == field)
    if applicant_type is not None:
        q = q.where(SchoolFact.applicant_type == applicant_type)
    if school_id is not None:
        q = q.where(SchoolFact.school_id == school_id)
    if status is not None:
        q = q.where(SchoolFact.status == status)
    return session.scalar(q)


def _harvard(session):
    return session.scalar(
        select(School)
        .join(SchoolIdentifier, SchoolIdentifier.school_id == School.id)
        .where(SchoolIdentifier.source == SOURCE_NAME, SchoolIdentifier.external_id == "166027")
    )


def _rebuilt(record, **changes):
    """A copy of a SchoolRecord with some fields replaced."""
    fields = {
        "unit_id": record.unit_id,
        "name": record.name,
        "city": record.city,
        "state": record.state,
        "latitude": record.latitude,
        "longitude": record.longitude,
        "website": record.website,
        "values": record.values,
    }
    fields.update(changes)
    return type(record)(**fields)


def test_ingests_schools_and_facts(session, sample_records):
    run = _run(session, sample_records)
    assert run.schools_seen == 2
    schools = session.scalars(select(School)).all()
    assert len(schools) == 2
    harvard = _harvard(session)
    assert harvard is not None
    assert harvard.name == "Harvard University"
    assert harvard.country == "US"
    assert harvard.region == "MA"
    assert harvard.latitude == pytest.approx(42.374471)
    assert harvard.longitude == pytest.approx(-71.118313)
    assert harvard.website == "https://www.harvard.edu"
    # 16 mapped values (Harvard has all fields; in-state + out-of-state are two
    # tuition_and_fees rows; on-campus and off-campus living add four more).
    facts = session.scalars(select(SchoolFact).where(SchoolFact.school_id == harvard.id)).all()
    assert len(facts) == 16


def test_the_run_is_logged_as_succeeded(session, sample_records):
    run = _run(session, sample_records)
    assert run.status == "succeeded"
    assert run.finished_at is not None
    assert run.error is None
    assert run.schools_seen == 2
    assert run.facts_written == 16
    stored = session.scalar(select(IngestionRun).where(IngestionRun.id == run.id))
    assert stored is not None and stored.status == "succeeded"


def test_every_fact_carries_provenance(session, sample_records):
    _run(session, sample_records)
    facts = session.scalars(select(SchoolFact)).all()
    assert facts, "expected facts"
    for fact in facts:
        if fact.field in ("other_living_costs", "other_living_costs_off_campus"):
            assert fact.source_url != SOURCE_URL
            assert fact.source_url.startswith(SOURCE_URL + "?")
            assert "latest.cost.booksupply" in fact.source_url
            expense = (
                "latest.cost.otherexpense.oncampus"
                if fact.field == "other_living_costs"
                else "latest.cost.otherexpense.offcampus"
            )
            assert expense in fact.source_url
            assert "id=" in fact.source_url
        else:
            assert fact.source_url == SOURCE_URL
        assert fact.fetched_at is not None
        # Each value keeps its real cohort year, not the run year.
        assert fact.academic_year in {"2024", "2024-25", "2025-26", "2019-20"}


def test_rerun_creates_no_duplicates(session, sample_records):
    _run(session, sample_records)
    schools_before = session.scalar(select(func.count(School.id)))
    facts_before = session.scalar(select(func.count(SchoolFact.id)))
    _run(session, sample_records)  # simulate a re-run after failure
    assert session.scalar(select(func.count(School.id))) == schools_before
    assert session.scalar(select(func.count(SchoolFact.id))) == facts_before


def test_rerun_updates_values_in_place(session, sample_records):
    _run(session, sample_records)
    harvard = sample_records[0]
    changed_values = [
        type(v)(
            field=v.field,
            kind=v.kind,
            value=0.05 if v.field == "admission_rate" else v.value,
            academic_year=v.academic_year,
            applicant_type=v.applicant_type,
        )
        for v in harvard.values
    ]
    _run(session, [_rebuilt(harvard, values=changed_values)])
    fact = _fact_value(session, "admission_rate")
    assert fact is not None
    assert float(fact.value_number) == 0.05


def test_unknown_college_has_no_facts(session, sample_records):
    _run(session, sample_records)
    college = session.scalar(
        select(School)
        .join(SchoolIdentifier, SchoolIdentifier.school_id == School.id)
        .where(SchoolIdentifier.external_id == "166683")
    )
    assert college is not None
    facts = session.scalars(select(SchoolFact).where(SchoolFact.school_id == college.id)).all()
    assert facts == []  # unknown stays unknown


def test_staleness_is_derived_from_the_academic_year():
    """No stored stale flag: the year on the row decides, on any day."""
    assert is_stale("2024", cycle_year=CYCLE_YEAR) is True  # Fall 2024, older than one cycle
    assert is_stale("2025-26", cycle_year=CYCLE_YEAR) is False  # within one cycle
    assert is_stale("2019-20", cycle_year=CYCLE_YEAR) is True  # completion cohort, old


def test_stale_threshold():
    assert stale_threshold(2026) == 2025
    assert current_cycle_year(dt.date(2026, 12, 17)) == 2026
    assert current_cycle_year(dt.date(2027, 3, 1)) == 2026


def test_per_field_years_are_kept(session, sample_records):
    """Each field keeps its own cohort year, so staleness can be derived correctly."""
    _run(session, sample_records)
    admission = _fact_value(session, "admission_rate")
    assert admission is not None and admission.academic_year == "2024"
    assert is_stale(admission.academic_year, CYCLE_YEAR) is True
    tuition = _fact_value(session, "tuition_and_fees", applicant_type=INTERNATIONAL)
    assert tuition is not None and tuition.academic_year == "2025-26"
    assert is_stale(tuition.academic_year, CYCLE_YEAR) is False


def test_a_disappeared_value_becomes_unknown(session, sample_records):
    """A value that drops out of the source for its current year is written back as unknown."""
    harvard = sample_records[0]
    _run(session, [harvard])
    assert _fact_value(session, "admission_rate") is not None

    # Re-ingest Harvard with no admission rate published anymore.
    dropped = _rebuilt(harvard, values=[v for v in harvard.values if v.field != "admission_rate"])
    _run(session, [dropped])
    fact = _fact_value(session, "admission_rate", status="unknown")
    assert fact is not None  # the row is still there...
    assert fact.status == "unknown"  # ...but it is now unknown, not the old 0.034.
    assert fact.value_number is None
    assert _fact_value(session, "admission_rate", status="known") is None


def test_a_yearly_refresh_keeps_last_years_rows(session, sample_records, monkeypatch):
    """Moving every year in FIELD_MAP forward must not erase the year before."""
    from worker import ingest as ingest_module
    from worker import scorecard as scorecard_module

    harvard = sample_records[0]
    _run(session, [harvard])
    before = session.scalar(select(func.count(SchoolFact.id)))

    # The next year's file: every year in FIELD_MAP moves forward by one, and the
    # payload carries the same values under those new years.
    def next_year(year: str) -> str:
        first = int(year.split("-", 1)[0]) + 1
        return str(first) if "-" not in year else f"{first}-{str(first + 1)[-2:]}"

    moved_map = {
        api: (field, kind, unit, next_year(year), applicant)
        for api, (field, kind, unit, year, applicant) in scorecard_module.FIELD_MAP.items()
    }
    monkeypatch.setattr(scorecard_module, "FIELD_MAP", moved_map)
    monkeypatch.setattr(ingest_module, "FIELD_MAP", moved_map)

    moved_values = [
        type(v)(
            field=v.field,
            kind=v.kind,
            value=v.value,
            academic_year=next_year(v.academic_year),
            applicant_type=v.applicant_type,
        )
        for v in harvard.values
    ]
    _run(session, [_rebuilt(harvard, values=moved_values)])

    # Last year's admission rate (2024) is history, still known, not unknown.
    old_admission = session.scalar(
        select(SchoolFact).where(
            SchoolFact.field == "admission_rate",
            SchoolFact.academic_year == "2024",
            SchoolFact.status == "known",
        )
    )
    assert old_admission is not None
    assert float(old_admission.value_number) == 0.034
    # And the new year was added alongside it, not replacing it.
    new_admission = session.scalar(
        select(SchoolFact).where(
            SchoolFact.field == "admission_rate",
            SchoolFact.academic_year == "2025",
            SchoolFact.status == "known",
        )
    )
    assert new_admission is not None
    assert session.scalar(select(func.count(SchoolFact.id))) == before * 2


def test_cost_of_attendance_is_domestic(session, sample_records):
    _run(session, sample_records)
    cost = _fact_value(session, "cost_of_attendance", applicant_type=DOMESTIC)
    assert cost is not None
    assert cost.applicant_type == DOMESTIC
    assert float(cost.value_number) == 86393.0
    # And the domestic-only value never appears as the international cost.
    assert _fact_value(session, "cost_of_attendance", applicant_type=ANY) is None


def test_tuition_is_out_of_state_international_and_in_state_domestic(session, sample_records):
    _run(session, sample_records)
    international = _fact_value(session, "tuition_and_fees", applicant_type=INTERNATIONAL)
    domestic = _fact_value(session, "tuition_and_fees", applicant_type=DOMESTIC)
    assert international is not None and domestic is not None
    assert float(international.value_number) == 57261.0
    assert float(domestic.value_number) == 57261.0
    # Neither tuition_and_fees row is stored as applicant_type "any".
    assert _fact_value(session, "tuition_and_fees", applicant_type=ANY) is None


def test_api_key_does_not_leak_into_audit_error():
    """An HTTP error's repr would carry the URL; the scrubber redacts any key."""
    err = RuntimeError(
        "Client error '403 Forbidden' for url 'https://api.data.gov/ed/collegescorecard/v1/schools"
        "?fields=id&api_key=SECRET123'"
    )
    scrubbed = _scrub_error(err)
    assert "SECRET123" not in scrubbed
    assert "api_key=" not in scrubbed


def test_scrub_error_keeps_plain_message():
    err = RuntimeError("api down")
    assert _scrub_error(err) == "RuntimeError: api down"


def test_failure_is_audited_and_rerun_is_clean(session, sample_records):
    def boom():
        yield sample_records[0]
        raise RuntimeError("api down")

    with pytest.raises(RuntimeError):
        _run(session, boom())
    runs = session.scalars(select(IngestionRun)).all()
    assert len(runs) == 1
    assert runs[0].status == "failed"
    assert runs[0].finished_at is not None
    assert runs[0].error is not None
    assert "api down" in runs[0].error
    # The scrubbed error never carries a URL with a key.
    assert "api_key=" not in (runs[0].error or "")
    # Data rolled back: re-running leaves no partial duplicates.
    _run(session, sample_records)
    assert session.scalar(select(func.count(School.id))) == 2
    facts = session.scalars(select(SchoolFact)).all()
    keys = [(f.school_id, f.field, f.academic_year, f.applicant_type, f.source_url) for f in facts]
    assert len(keys) == len(set(keys))


def test_living_costs_ingested_as_any_with_2025_26_year(session, sample_records):
    """Issue #45: housing and other_living_costs stored for all applicants in 2025-26."""
    _run(session, sample_records)
    housing = _fact_value(session, "housing", applicant_type=ANY)
    other = _fact_value(session, "other_living_costs", applicant_type=ANY)
    assert housing is not None and float(housing.value_number) == 22130.0
    assert other is not None and float(other.value_number) == 6427.0
    assert housing.academic_year == "2025-26" and other.academic_year == "2025-26"
    assert housing.currency == "USD" and other.currency == "USD"
    # Never stored for domestic-only applicant types.
    assert _fact_value(session, "housing", applicant_type=DOMESTIC) is None
    assert _fact_value(session, "other_living_costs", applicant_type=DOMESTIC) is None

    # Issue #47: off-campus figures are stored under their own fields, same year/type.
    housing_off = _fact_value(session, "housing_off_campus", applicant_type=ANY)
    other_off = _fact_value(session, "other_living_costs_off_campus", applicant_type=ANY)
    assert housing_off is not None and float(housing_off.value_number) == 18000.0
    assert other_off is not None and float(other_off.value_number) == 7000.0
    assert housing_off.academic_year == "2025-26" and other_off.academic_year == "2025-26"
    assert housing_off.currency == "USD" and other_off.currency == "USD"


def test_partial_living_sum_is_unknown_not_partial(session, sample_records):
    """Missing books or on-campus other expense leaves other_living_costs unknown."""
    for missing_api_field in (
        "latest.cost.booksupply",
        "latest.cost.otherexpense.oncampus",
    ):
        # Fresh session per run isn't needed: only one school row per external_id,
        # and each partial variant writes no known other_living_costs row.
        raw = dict(SAMPLE_PAYLOAD["results"][0])
        raw[missing_api_field] = None
        _run(session, [map_record(raw)])
        known = _fact_value(session, "other_living_costs", status="known")
        assert known is None  # cost model names other_living_costs as the missing part
        # Housing is complete on its own and stays known.
        housing = _fact_value(session, "housing", status="known")
        assert housing is not None and float(housing.value_number) == 22130.0


def test_only_off_campus_figures_store_no_on_campus_living_rows(session):
    """A school with only off-campus estimates (#47) stores those apart, never in housing."""
    raw = {
        "id": 166683,
        "school.name": "Off Campus Only College",
        "latest.cost.roomboard.offcampus": 14000,
        "latest.cost.otherexpense.offcampus": 4000,
        "latest.cost.booksupply": 1500,
    }
    _run(session, [map_record(raw)])
    college = session.scalar(
        select(School).join(SchoolIdentifier).where(SchoolIdentifier.external_id == "166683")
    )
    assert college is not None
    assert _fact_value(session, "housing", school_id=college.id) is None
    assert _fact_value(session, "other_living_costs", school_id=college.id) is None
    housing_off = _fact_value(session, "housing_off_campus", school_id=college.id)
    other_off = _fact_value(session, "other_living_costs_off_campus", school_id=college.id)
    assert housing_off is not None and float(housing_off.value_number) == 14000.0
    assert other_off is not None and float(other_off.value_number) == 5500.0


def test_disappeared_off_campus_sum_flips_to_unknown_without_duplicates(session, sample_records):
    """An off-campus sum losing one input flips to unknown on the same row; on-campus is intact."""
    from urllib.parse import parse_qs, urlparse

    _run(session, [sample_records[0]])
    known = _fact_value(session, "other_living_costs_off_campus", status="known")
    assert known is not None
    row_id = known.id
    qs = parse_qs(urlparse(known.source_url).query)
    assert qs["id"] == ["166027"]
    assert qs["fields"] == ["id,latest.cost.booksupply,latest.cost.otherexpense.offcampus"]

    raw = dict(SAMPLE_PAYLOAD["results"][0])
    raw["latest.cost.otherexpense.offcampus"] = None
    _run(session, [map_record(raw)])
    unknown = _fact_value(session, "other_living_costs_off_campus", status="unknown")
    assert unknown is not None and unknown.id == row_id and unknown.value_number is None
    _run(session, [map_record(raw)])
    rows = session.scalars(
        select(SchoolFact).where(SchoolFact.field == "other_living_costs_off_campus")
    ).all()
    assert len(rows) == 1
    # On-campus living figures are untouched by an off-campus change.
    assert _fact_value(session, "other_living_costs", status="known") is not None
    housing_off = _fact_value(session, "housing_off_campus", status="known")
    assert housing_off is not None and float(housing_off.value_number) == 18000.0


def test_disappeared_living_sum_flips_to_unknown_without_duplicates(session, sample_records):
    """A previously known sum whose input vanishes becomes unknown on the same row."""
    from urllib.parse import parse_qs, urlparse

    harvard = sample_records[0]
    _run(session, [harvard])
    known = _fact_value(session, "other_living_costs", status="known")
    assert known is not None
    row_id = known.id
    url = known.source_url
    qs = parse_qs(urlparse(url).query)
    assert qs["id"] == ["166027"]
    assert qs["fields"] == ["id,latest.cost.booksupply,latest.cost.otherexpense.oncampus"]

    raw = dict(SAMPLE_PAYLOAD["results"][0])
    raw["latest.cost.otherexpense.oncampus"] = None
    _run(session, [map_record(raw)])
    unknown = _fact_value(session, "other_living_costs", status="unknown")
    assert unknown is not None and unknown.id == row_id and unknown.value_number is None
    _run(session, [map_record(raw)])
    rows = session.scalars(select(SchoolFact).where(SchoolFact.field == "other_living_costs")).all()
    assert len(rows) == 1
