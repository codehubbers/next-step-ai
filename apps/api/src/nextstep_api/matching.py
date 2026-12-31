"""Matching rules: reach, match, safety, or not enough data (issue #12, ADR 0001).

The rules come from docs/architecture.md (Matching: data first, AI second). They are a
starting point to tune against real cases, so the thresholds are named constants and every
label carries the rules that produced it and the facts it read:

- Reach: admission rate under 20%, or the student's score below the school's 25th
  percentile. The "or" is deliberate: a false reach costs the student less than a false
  safety.
- Safety: admission rate of 50% or more, and the student's score at or above the school's
  75th percentile. Both percentiles come from the same source, applicants and cohort.
- Match: everything else with enough data.
- Not enough data: no admission rate, or the student has a score and the school publishes no
  range for it. Listed apart, never labeled.
- No test score: matched on the admission rate alone, never labeled Safety, and the reason
  is kept so the explanation can say why.

Every label also carries the caveat that published admission rates cover all applicants, not
international ones, unless the rate used is one published for international students.

When the student has both an SAT and an ACT score, each one the school publishes a range for
is compared, and the more cautious reading wins: one score below the 25th percentile is
enough for Reach, and Safety needs every compared score at or above the 75th percentile.

Scorecard publishes SAT percentiles by section. When no combined range exists, the reading
and math endpoints are summed for a rough total range. A sum of percentiles is not a
percentile of the sum, so every such comparison carries SAT_RANGE_IS_APPROXIMATE.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from nextstep_api.facts import Fact, for_international, latest, of_cycle

# Thresholds of the first rules, to tune in phase 1.
REACH_RATE = Decimal("0.20")
SAFETY_RATE = Decimal("0.50")

Test = Literal["sat", "act"]


class Label(StrEnum):
    REACH = "reach"
    MATCH = "match"
    SAFETY = "safety"
    NOT_ENOUGH_DATA = "not_enough_data"


class Reason(StrEnum):
    """Why a school got its label, for the explanation. Several can apply at once."""

    RATE_UNDER_REACH = "admission_rate_under_20_percent"
    SCORE_BELOW_25TH = "score_below_25th_percentile"
    RATE_AND_SCORE_SAFE = "admission_rate_50_percent_and_score_at_75th_percentile"
    OTHER_WITH_DATA = "neither_reach_nor_safety"
    NO_TEST_SCORE = "no_test_score_so_no_safety_label"
    NO_ADMISSION_RATE = "no_admission_rate"
    NO_SCORE_RANGE = "no_score_range_for_the_student_tests"


class Caveat(StrEnum):
    RATES_COVER_ALL_APPLICANTS = "admission_rates_cover_all_applicants_not_internationals"
    SAT_RANGE_IS_APPROXIMATE = "sat_total_range_is_sum_of_section_percentiles"


@dataclass(frozen=True)
class Scores:
    """The student's admission test scores; None means the student didn't give one."""

    sat_total: int | None = None
    act_composite: int | None = None

    def given(self) -> dict[Test, int]:
        scores: dict[Test, int | None] = {"sat": self.sat_total, "act": self.act_composite}
        return {test: score for test, score in scores.items() if score is not None}


@dataclass(frozen=True)
class Comparison:
    """One score against a published range or an approximate SAT total range."""

    test: Test
    score: int
    p25: Fact
    p75: Fact | None
    sums_sat_sections: bool = False

    @property
    def below_25th(self) -> bool:
        return Decimal(self.score) < self.p25.value

    @property
    def at_or_above_75th(self) -> bool:
        return self.p75 is not None and Decimal(self.score) >= self.p75.value


@dataclass(frozen=True)
class Classification:
    label: Label
    reasons: tuple[Reason, ...]
    # The facts the label was read from, for the sources shown next to it.
    admission_rate: Fact | None
    comparisons: tuple[Comparison, ...]
    caveats: tuple[Caveat, ...]


def _same_range(year: list[Fact], anchor: Fact) -> list[Fact]:
    return [
        f
        for f in year
        if f.source_url == anchor.source_url
        and f.applicant_type == anchor.applicant_type
        and f.academic_year == anchor.academic_year
    ]


def _summed_sat_percentile(year: list[Fact], percentile: str) -> Fact | None:
    """An approximate SAT total endpoint from reading and math in one published range."""
    reading = for_international(year, f"sat_reading_{percentile}_percentile")
    if reading is None:
        return None
    math = latest(
        _same_range(year, reading),
        f"sat_math_{percentile}_percentile",
        (reading.applicant_type,),
    )
    if math is None:
        return None
    return Fact(
        field=f"sat_{percentile}_percentile",
        status="known",
        value=reading.value + math.value,
        currency=None,
        applicant_type=reading.applicant_type,
        academic_year=reading.academic_year,
        source_url=reading.source_url,
        fetched_at=max(reading.fetched_at, math.fetched_at),
    )


def _comparisons(year: list[Fact], scores: dict[Test, int]) -> tuple[Comparison, ...]:
    found = []
    for test, score in scores.items():
        p25 = for_international(year, f"{test}_25th_percentile")
        sums_sat_sections = False
        if test == "sat" and p25 is None:
            p25 = _summed_sat_percentile(year, "25th")
            sums_sat_sections = p25 is not None
        if p25 is None:
            continue
        # Both ends come from one source, applicant type and cohort. Without a matching 75th
        # percentile the score can still be a Reach, never a Safety.
        same_range = _same_range(year, p25)
        if sums_sat_sections:
            p75 = _summed_sat_percentile(same_range, "75th")
        else:
            p75 = latest(same_range, f"{test}_75th_percentile", (p25.applicant_type,))
        found.append(Comparison(test, score, p25, p75, sums_sat_sections))
    return tuple(found)


def classify(scores: Scores | None, facts: Iterable[Fact], academic_year: str) -> Classification:
    """The label for an admission cycle, with the reasons and source facts behind it."""
    cycle = of_cycle(facts, academic_year)
    given = (scores or Scores()).given()
    rate = for_international(cycle, "admission_rate")
    comparisons = _comparisons(cycle, given)
    # Published rates usually cover all applicants; a rate the school publishes for
    # international students needs no such warning.
    international_rate = rate is not None and rate.applicant_type == "international"
    caveats = [] if international_rate else [Caveat.RATES_COVER_ALL_APPLICANTS]
    if any(c.sums_sat_sections for c in comparisons):
        caveats.append(Caveat.SAT_RANGE_IS_APPROXIMATE)

    def result(label: Label, *reasons: Reason) -> Classification:
        return Classification(label, reasons, rate, comparisons, tuple(caveats))

    missing = []
    if rate is None:
        missing.append(Reason.NO_ADMISSION_RATE)
    if given and not comparisons:
        missing.append(Reason.NO_SCORE_RANGE)
    if missing:
        return result(Label.NOT_ENOUGH_DATA, *missing)

    reach = []
    if rate.value < REACH_RATE:
        reach.append(Reason.RATE_UNDER_REACH)
    if any(c.below_25th for c in comparisons):
        reach.append(Reason.SCORE_BELOW_25TH)
    no_score = () if given else (Reason.NO_TEST_SCORE,)
    if reach:
        return result(Label.REACH, *reach, *no_score)

    if not given:
        return result(Label.MATCH, Reason.OTHER_WITH_DATA, *no_score)
    if rate.value >= SAFETY_RATE and all(c.at_or_above_75th for c in comparisons):
        return result(Label.SAFETY, Reason.RATE_AND_SCORE_SAFE)
    return result(Label.MATCH, Reason.OTHER_WITH_DATA)
