"""Idempotent ingestion job for the College Scorecard source.

Catalog writes go through the shared `next_step_data` models, so the
catalog schema's provenance and unknown-never-zero constraints apply here
too (ADR 0007). Re-running the job creates no duplicates: schools are
matched on (source, external_id) via `school_identifier`, and facts on
(field, academic year, applicant type, school, source) via the unique
constraint on `school_fact` (ADR 0007).

Each value keeps the academic year its cohort really applies to
(docs/data-sources.md / the data dictionary), not the year the job runs in.
Staleness is not stored: it moves when the calendar moves, not only when
the job runs, so it is derived from `academic_year` at read time (see
`is_stale`).

A value that disappears from the source for the year FIELD_MAP currently
maps is written back as `unknown`. Rows from earlier years are history and
are left alone when the years in FIELD_MAP move forward.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping

from next_step_data.models import (
    IngestionRun,
    School,
    SchoolFact,
    SchoolIdentifier,
)
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .scorecard import (
    FIELD_MAP,
    SOURCE_NAME,
    SchoolRecord,
    ScorecardClient,
)

JOB_NAME = "scorecard"


def current_cycle_year(today: dt.date | None = None) -> int:
    """Academic year whose fall term starts the current admission cycle.

    In December 2026 the running cycle is 2026 (fall 2026 entry); before
    August the cycle that just started is the previous year's.
    """
    today = today or dt.date.today()
    return today.year if today.month >= 8 else today.year - 1


def stale_threshold(cycle_year: int) -> int:
    """Values whose academic year starts below this are stale.

    Academic years are stored as the fall start year ("2024") or a range
    ("2024-25"); the leading year is what the threshold compares against.
    Older than one admission cycle means the fall year is below
    `cycle_year - 1`.
    """
    return cycle_year - 1


def _year_start(academic_year: str) -> int:
    """The leading (fall) year of a stored academic year, e.g. 2024 for '2024-25'."""
    return int(academic_year.split("-", 1)[0])


def is_stale(academic_year: str, cycle_year: int | None = None) -> bool:
    """True when a value's year is older than one admission cycle.

    Derived from the year on the row, so it is right on any day, not only
    after a run. The API can call this when it reads a fact instead of
    trusting a stored flag that would be wrong every August.
    """
    return _year_start(academic_year) < stale_threshold(cycle_year or current_cycle_year())


def current_years_by_field() -> dict[str, set[str]]:
    """The academic years FIELD_MAP currently maps for each fact field.

    Used to tell a value that disappeared for the year we publish from a
    value from an earlier year, which is history and must not be erased
    when the year in FIELD_MAP moves forward.
    """
    years: dict[str, set[str]] = {}
    for _api_field, (fact_field, _kind, _unit, academic_year, _applicant) in FIELD_MAP.items():
        years.setdefault(fact_field, set()).add(academic_year)
    return years


def _scrub_error(exc: BaseException) -> str:
    """An error message with no request URL, so no API key reaches the audit row.

    httpx includes the request URL in an HTTPStatusError's repr/str, and the
    URL would carry the key if it were a query parameter. The key travels
    in the X-Api-Key header, so the URL is clean; this scrub is a second line
    of defense that also strips any stray `api_key=` token.
    """
    msg = type(exc).__name__ + ": " + str(exc)
    if "api_key=" in msg:
        msg = msg.split("api_key=", 1)[0].rstrip("?&") + " <api_key redacted>"
    return msg


def _upsert_school(session: Session, record: SchoolRecord) -> School:
    """Match a school by its source identifier, or create it.

    The catalog keys schools on an immutable id and keeps source ids in
    `school_identifier` (ADR 0007), so re-running updates the same row
    instead of creating a parallel `school` per source.
    """
    identifier = session.scalar(
        select(SchoolIdentifier).where(
            SchoolIdentifier.source == SOURCE_NAME,
            SchoolIdentifier.external_id == record.unit_id,
        )
    )
    if identifier is None:
        school = School(country="US", name=record.name)
        session.add(school)
        session.flush()
        session.add(
            SchoolIdentifier(school_id=school.id, source=SOURCE_NAME, external_id=record.unit_id)
        )
    else:
        school = session.get(School, identifier.school_id)
    assert school is not None
    school.name = record.name
    school.city = record.city
    school.region = record.state
    school.latitude = record.latitude
    school.longitude = record.longitude
    school.website = record.website
    return school


def _upsert_fact(
    session: Session,
    school: School,
    field: str,
    kind: str,
    academic_year: str,
    applicant_type: str,
    status: str,
    value: float | None,
    currency: str | None,
    source_url: str,
    fetched_at: dt.datetime,
) -> bool:
    """Insert or update one fact row. Returns True if a row was written.

    A row is matched on the catalog's unique key (field, academic year,
    applicant type, school, source), so a re-run updates in place. Writing
    `status='unknown'` (value None) for a value that disappeared from the
    source keeps the absence visible instead of leaving a stale known value.
    """
    fact = session.scalar(
        select(SchoolFact).where(
            SchoolFact.school_id == school.id,
            SchoolFact.field == field,
            SchoolFact.academic_year == academic_year,
            SchoolFact.applicant_type == applicant_type,
            SchoolFact.source_url == source_url,
        )
    )
    if fact is None:
        fact = SchoolFact(
            school_id=school.id,
            field=field,
            kind=kind,
            applicant_type=applicant_type,
            status=status,
            value_number=value,
            currency=currency,
            academic_year=academic_year,
            source_url=source_url,
            fetched_at=fetched_at,
        )
        session.add(fact)
        return True
    fact.kind = kind
    fact.status = status
    fact.value_number = value
    fact.currency = currency
    fact.source_url = source_url
    fact.fetched_at = fetched_at
    return True


def _mark_disappeared_unknown(
    session: Session,
    school: School,
    source_url: str,
    seen_keys: set[tuple[str, str, str]],
    fetched_at: dt.datetime,
    current_years: Mapping[str, set[str]],
) -> int:
    """Values this source had for a year FIELD_MAP still maps, but no longer publishes.

    Without this, a value that drops out of the payload stays current
    forever. We write it back as unknown (value None) on its existing row,
    keyed by the same unique constraint, so the absence is visible rather
    than silently retained.

    Only rows whose academic year FIELD_MAP still uses for that field are
    touched: when the years move forward (2019-20 -> 2020-21) the previous
    year's rows are history and must not be erased.
    """
    written = 0
    # Match both rows stored under the run's URL and rows carrying a
    # per-value query URL on the same endpoint (e.g. other_living_costs).
    existing = session.scalars(
        select(SchoolFact).where(
            SchoolFact.school_id == school.id,
            or_(
                SchoolFact.source_url == source_url,
                SchoolFact.source_url.like(f"{source_url}?%"),
            ),
        )
    )
    for fact in existing:
        if fact.academic_year not in current_years.get(fact.field, set()):
            continue  # an earlier year we no longer publish: keep it
        key = (fact.field, fact.academic_year, fact.applicant_type)
        if key in seen_keys or fact.status == "unknown":
            continue
        fact.status = "unknown"
        fact.value_number = None
        fact.currency = None
        fact.fetched_at = fetched_at
        written += 1
    return written


def run_ingestion(
    session: Session,
    records: Iterable[SchoolRecord],
    source_url: str,
) -> IngestionRun:
    """Ingest records idempotently and record one run in catalog.ingestion_run."""
    current_years = current_years_by_field()
    started = dt.datetime.now(dt.UTC)
    run = IngestionRun(source=JOB_NAME, status="running", started_at=started)
    session.add(run)
    session.flush()
    fetched_at = started
    schools_seen = facts_written = 0
    try:
        for record in records:
            school = _upsert_school(session, record)
            schools_seen += 1
            seen_keys: set[tuple[str, str, str]] = set()
            for mv in record.values:
                currency = "USD" if mv.kind == "amount" else None
                facts_written += _upsert_fact(
                    session,
                    school,
                    field=mv.field,
                    kind=mv.kind,
                    academic_year=mv.academic_year,
                    applicant_type=mv.applicant_type,
                    status="known",
                    value=mv.value,
                    currency=currency,
                    source_url=mv.source_url or source_url,
                    fetched_at=fetched_at,
                )
                seen_keys.add((mv.field, mv.academic_year, mv.applicant_type))
            facts_written += _mark_disappeared_unknown(
                session, school, source_url, seen_keys, fetched_at, current_years
            )
        run.status = "succeeded"
        run.finished_at = dt.datetime.now(dt.UTC)
        run.schools_seen = schools_seen
        run.facts_written = facts_written
    except Exception as exc:  # audit the failure, then roll data back
        session.rollback()
        failed = IngestionRun(
            source=JOB_NAME,
            status="failed",
            started_at=started,
            finished_at=dt.datetime.now(dt.UTC),
            schools_seen=schools_seen,
            facts_written=facts_written,
            error=_scrub_error(exc) or type(exc).__name__,
        )
        session.add(failed)
        session.commit()  # keep only the run log; re-running stays idempotent
        raise
    session.commit()
    return run


def run_scorecard_job(
    session: Session,
    client: ScorecardClient | None = None,
) -> IngestionRun:
    """Full job: fetch every school from the API and ingest it.

    Each value keeps the academic year its cohort really applies to
    (see FIELD_MAP), so there is no single run-wide year to pass in.
    """
    client = client or ScorecardClient()
    return run_ingestion(session, client.iter_schools(), source_url=client.api_url())
