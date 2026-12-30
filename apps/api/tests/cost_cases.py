"""The two cost test cases of docs/architecture.md (Cost: unknown is not zero), issue #14.

Shared data, so every layer runs the same cases: today the cost model and the matching rules,
later the shortlist and its explanation. The numbers are the ones in the architecture doc.

Case 1: school A has tuition but no living costs; school B costs $21,000. With a $20,000
budget, B is over budget and A's cost is unknown: A is never "within budget" and never cheaper.

Case 2: school C publishes aid for domestic students only. Its cost is shown without that aid,
and nothing calls C affordable because of it.
"""

from datetime import UTC, datetime
from decimal import Decimal

from nextstep_api.facts import Fact
from nextstep_api.profile import Profile

YEAR = "2026-27"
FETCHED = datetime(2026, 12, 1, tzinfo=UTC)


def fact(school: str, field: str, value, applicant_type="any", currency="USD") -> Fact:
    return Fact(
        field=field,
        status="known",
        value=Decimal(str(value)),
        currency=currency,
        applicant_type=applicant_type,
        academic_year=YEAR,
        source_url=f"https://{school}.example.edu/facts",
        fetched_at=FETCHED,
    )


def admissions(school: str, rate: str, sat_25th: int, sat_75th: int) -> list[Fact]:
    """What matching reads, so each school also gets a label. Rates and ranges have no currency."""
    return [
        fact(school, "admission_rate", rate, currency=None),
        fact(school, "sat_25th_percentile", sat_25th, currency=None),
        fact(school, "sat_75th_percentile", sat_75th, currency=None),
    ]


# The student, as the check screen sends them (#24): a $20,000 yearly budget and an SAT score.
STUDENT = Profile.model_validate(
    {
        "grades": {"grading_system": "us_gpa_4", "gpa": 3.6},
        "test_scores": {"sat_total": 1350},
        "budget": {"yearly_amount": 20000, "currency": "USD"},
        "target_countries": ["US"],
    }
)

# Case 1. A: $18,000 tuition, living costs missing. B: $16,000 tuition + $5,000 living = $21,000.
SCHOOL_A = [
    fact("a", "tuition_and_fees", 18000),
    *admissions("a", "0.45", 1200, 1400),
]
SCHOOL_B = [
    fact("b", "tuition_and_fees", 16000),
    fact("b", "housing", 3500),
    fact("b", "other_living_costs", 1500),
    *admissions("b", "0.30", 1250, 1450),
]

# Case 2. C costs $26,000 and publishes $10,000 of aid for domestic students only. Subtracted,
# that aid would bring C to $16,000, under the budget; it must never be.
SCHOOL_C = [
    fact("c", "tuition_and_fees", 20000),
    fact("c", "housing", 4500),
    fact("c", "other_living_costs", 1500),
    fact("c", "aid", 10000, applicant_type="domestic"),
    *admissions("c", "0.60", 1100, 1300),
]
