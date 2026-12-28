"""Values about a school, as the API reads them from `catalog.school_fact` (ADR 0003).

Shared by the cost model and the matching rules, so both read a value the same way: for an
international student, from the requested academic year, and never from a row stored as
unknown.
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


def of_year(facts: Iterable[Fact], academic_year: str) -> list[Fact]:
    return [f for f in facts if f.academic_year == academic_year]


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
