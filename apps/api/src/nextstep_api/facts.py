"""Values about a school, as the API reads them from `catalog.school_fact` (ADR 0003).

Shared by the cost model and the matching rules, so both read a value the same way: for an
international student, from the latest cohorts available for an admission cycle, and never
from a row stored as unknown.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

ApplicantType = Literal["any", "domestic", "international"]


@dataclass(frozen=True)
class Fact:
    """One value about a school, as stored in `catalog.school_fact` (ADR 0003)."""

    field: str
    status: Literal["known", "unknown"]
    value: Decimal | None
    currency: str | None
    applicant_type: ApplicantType
    academic_year: str
    source_url: str
    fetched_at: datetime


def _year_start(academic_year: str) -> int:
    return int(academic_year.split("-", 1)[0])


def of_cycle(
    facts: Iterable[Fact],
    admission_cycle: str,
    *,
    max_cohort_lag_years: int | None = None,
) -> list[Fact]:
    """The latest cohort of each field and applicant type available for an admission cycle.

    Sources such as Scorecard publish admission, cost and completion values for different
    cohorts. Select each field independently instead of requiring one shared year, keep the
    real cohort on every fact, and never reach into a future cycle. An unknown value in the
    latest cohort stays in the result so it cannot resurrect an older known value.
    `max_cohort_lag_years` optionally ignores cohorts starting more than that many years
    before the cycle's start year.
    """
    cycle_start = _year_start(admission_cycle)
    min_year_start = (
        cycle_start - max_cohort_lag_years if max_cohort_lag_years is not None else None
    )
    candidates = [
        f
        for f in facts
        if _year_start(f.academic_year) <= cycle_start
        and (min_year_start is None or _year_start(f.academic_year) >= min_year_start)
    ]
    newest: dict[tuple[str, str], int] = {}
    for fact in candidates:
        key = (fact.field, fact.applicant_type)
        year_start = _year_start(fact.academic_year)
        newest[key] = max(newest.get(key, year_start), year_start)
    return [
        f for f in candidates if _year_start(f.academic_year) == newest[(f.field, f.applicant_type)]
    ]


def latest(facts: Iterable[Fact], field: str, applicant_types: tuple[str, ...]) -> Fact | None:
    """The most recently fetched known value of `field` for one of `applicant_types`."""
    known = [
        f
        for f in facts
        if f.field == field
        and f.applicant_type in applicant_types
        and f.status == "known"
        and f.value is not None
    ]
    return max(known, key=lambda f: f.fetched_at) if known else None


def for_international(facts: Iterable[Fact], field: str) -> Fact | None:
    """The value of `field` for an international student, or None when it isn't known.

    A value published for international students wins over one for any applicant; a value
    for domestic students is never used. When several sources publish a known value, the
    most recently fetched one is used.

    A value stored as unknown for international students also falls back to the one for
    any applicant: "unknown" says a source didn't publish it, not that it differs, and the
    value for any applicant covers international students unless they have their own.
    """
    facts = list(facts)
    return latest(facts, field, ("international",)) or latest(facts, field, ("any",))
