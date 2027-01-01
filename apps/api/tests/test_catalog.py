from datetime import UTC, datetime
from decimal import Decimal

import pytest
from next_step_data.models import FactField, SchoolFact
from next_step_data.models import School as SchoolRow
from sqlalchemy import event, insert, select

from nextstep_api.catalog import load_schools
from nextstep_api.cost import Budget
from nextstep_api.facts import Fact
from nextstep_api.shortlist import build_shortlist
from tests.cost_cases import SCHOOL_A, SCHOOL_B, STUDENT, YEAR, fact

UNKNOWN_HOUSING = Fact(
    field="housing",
    status="unknown",
    value=None,
    currency=None,
    applicant_type="any",
    academic_year=YEAR,
    source_url="https://s.example.edu/facts",
    fetched_at=datetime(2026, 12, 1, tzinfo=UTC),
)


@pytest.fixture
def add(db):
    """Stores a school with its facts, as the worker would, and returns its id."""
    kinds = dict(db.execute(select(FactField.name, FactField.kind)).all())

    def _add(name, facts=(), country="US") -> str:
        school_id = db.execute(
            insert(SchoolRow).values(name=name, country=country).returning(SchoolRow.id)
        ).scalar_one()
        for f in facts:
            db.execute(
                insert(SchoolFact).values(
                    school_id=school_id,
                    field=f.field,
                    kind=kinds[f.field],
                    status=f.status,
                    value_number=f.value,
                    currency=f.currency,
                    applicant_type=f.applicant_type,
                    academic_year=f.academic_year,
                    source_url=f.source_url,
                    fetched_at=f.fetched_at,
                )
            )
        return str(school_id)

    return _add


def test_every_fact_comes_back_as_it_was_stored(db, add):
    # An unknown value, a domestic one and two years: none of them is the reader's to drop.
    facts = (
        fact("s", "tuition_and_fees", "18000.50", applicant_type="international"),
        fact("s", "tuition_and_fees", 9000, applicant_type="domestic"),
        fact("s", "admission_rate", "0.045", currency=None),
        UNKNOWN_HOUSING,
    )
    id = add("S", facts)

    (school,) = load_schools(db, ["US"])

    assert (school.id, school.name, school.country) == (id, "S", "US")
    assert school.facts == facts
    assert isinstance(school.facts[0].value, Decimal)
    assert school.facts[0].fetched_at.utcoffset() is not None


def test_only_the_countries_asked_for_are_read(db, add):
    add("American")
    add("British", country="GB")
    add("Canadian", country="CA")

    assert [s.name for s in load_schools(db, ["US", "GB"])] == ["American", "British"]
    assert load_schools(db, ["FR"]) == []
    assert load_schools(db, []) == []


def test_a_school_without_facts_is_kept(db, add):
    add("Bare")

    (school,) = load_schools(db, ["US"])
    assert school.facts == ()

    result = build_shortlist(STUDENT, [school], YEAR)
    assert [s.name for s in result.not_enough_data] == ["Bare"]


def test_a_text_fact_is_left_out_and_its_school_kept(db, add):
    db.execute(insert(FactField).values(name="motto", kind="text", description="For this test."))
    school_id = add("S")
    db.execute(
        insert(SchoolFact).values(
            school_id=int(school_id),
            field="motto",
            kind="text",
            status="known",
            value_text="Veritas",
            language="la",
            academic_year=YEAR,
            source_url="https://s.example.edu/facts",
            fetched_at=UNKNOWN_HOUSING.fetched_at,
        )
    )

    (school,) = load_schools(db, ["US"])
    assert school.facts == ()


def test_schools_with_the_same_name_keep_their_own_facts(db, add):
    one = add("Union", [fact("one", "housing", 1000)])
    two = add("Union", [fact("two", "housing", 2000)])

    found = {s.id: [f.value for f in s.facts] for s in load_schools(db, ["US"])}
    assert found == {one: [Decimal(1000)], two: [Decimal(2000)]}


def test_one_query_however_many_schools(db, add):
    for i in range(5):
        add(f"S{i}", SCHOOL_B)
    queries = []
    event.listen(db, "before_cursor_execute", lambda *args: queries.append(args[2]))

    assert len(load_schools(db, ["US"])) == 5
    assert len(queries) == 1


def test_the_first_cost_case_holds_from_the_database(db, add):
    # Case 1 of #14: A's housing is missing, B is $1,000 over a $20,000 budget.
    add("A", SCHOOL_A)
    add("B", SCHOOL_B)

    result = build_shortlist(STUDENT, load_schools(db, ["US"]), YEAR)

    a, b = sorted(result.schools, key=lambda s: s.name)
    assert (a.budget, a.cost.total) == (Budget.UNKNOWN, None)
    assert "housing" in a.cost.missing
    assert (b.budget, b.over_budget_by) == (Budget.OVER, Decimal(1000))
