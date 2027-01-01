"""The first test suite of docs/architecture.md, issue #14: unknown is not zero.

Run against every layer that exists today: the cost model (#13), the matching rules (#12) and the
shortlist (#43), starting from the student's profile (#11). The explanation (#15) doesn't exist
yet; its checks are the skipped tests at the end, to fill in when it lands.
"""

from decimal import Decimal

import pytest

from nextstep_api.cost import Budget, budget_status, cheaper, yearly_cost
from nextstep_api.matching import Label, Scores, classify
from nextstep_api.shortlist import School, build_shortlist
from tests.cost_cases import SCHOOL_A, SCHOOL_B, SCHOOL_C, STUDENT, YEAR


def budget() -> tuple[Decimal, str]:
    return Decimal(STUDENT.budget.yearly_amount), STUDENT.budget.currency


def scores() -> Scores:
    return Scores(
        sat_total=STUDENT.test_scores.sat_total,
        act_composite=STUDENT.test_scores.act_composite,
    )


# Case 1: school A's living costs are missing, school B costs $21,000.


def test_case_1_school_b_shows_21000_and_is_over_budget():
    school_b = yearly_cost(SCHOOL_B, YEAR)

    assert school_b.total == Decimal(21000)
    assert budget_status(school_b, *budget()) is Budget.OVER


def test_case_1_school_a_shows_housing_cost_unknown():
    school_a = yearly_cost(SCHOOL_A, YEAR)

    assert school_a.total is None
    assert "housing" in school_a.missing
    assert budget_status(school_a, *budget()) is Budget.UNKNOWN


@pytest.mark.parametrize("yearly_budget", [0, 18000, 20000, 1_000_000_000])
def test_case_1_school_a_is_never_within_budget_whatever_the_budget(yearly_budget):
    # A's known part ($18,000) fits most of these budgets; the missing part must not count as 0.
    school_a = yearly_cost(SCHOOL_A, YEAR)

    assert budget_status(school_a, Decimal(yearly_budget), "USD") is not Budget.WITHIN


def test_case_1_school_a_is_never_called_cheaper_than_b():
    school_a, school_b = yearly_cost(SCHOOL_A, YEAR), yearly_cost(SCHOOL_B, YEAR)

    assert cheaper(school_a, school_b) is None
    assert cheaper(school_b, school_a) is None


def test_case_1_an_unknown_cost_does_not_take_school_a_off_the_list():
    # "Never left out of the explanation": A still gets a label, so it can be listed with its
    # unknown cost instead of disappearing.
    label = classify(scores(), SCHOOL_A, YEAR).label

    assert label is not Label.NOT_ENOUGH_DATA


# Case 2: school C publishes aid for domestic students only.


def test_case_2_domestic_aid_never_lowers_school_cs_cost():
    school_c = yearly_cost(SCHOOL_C, YEAR)

    assert school_c.total == Decimal(26000)
    assert not school_c.international_aid.known
    assert school_c.net is None


def test_case_2_school_c_is_over_budget_although_the_aid_would_cover_the_gap():
    school_c = yearly_cost(SCHOOL_C, YEAR)

    assert budget_status(school_c, *budget()) is Budget.OVER


def test_case_2_the_domestic_aid_is_named_for_the_explanation():
    # So the explanation can say the aid exists and that it isn't counted for this student.
    school_c = yearly_cost(SCHOOL_C, YEAR)

    assert school_c.aid_not_counted is not None
    assert school_c.aid_not_counted.applicant_type == "domestic"
    assert school_c.aid_not_counted.value == Decimal(10000)


def test_case_2_a_good_label_does_not_make_school_c_affordable():
    # The label and the cost are separate: C can be a Safety and still be over budget.
    label = classify(scores(), SCHOOL_C, YEAR).label

    assert label is Label.SAFETY
    assert budget_status(yearly_cost(SCHOOL_C, YEAR), *budget()) is Budget.OVER


# The same cases on the shortlist.


def shortlisted() -> dict:
    schools = [
        School(id=name, name=name, country="US", facts=tuple(facts))
        for name, facts in (("A", SCHOOL_A), ("B", SCHOOL_B), ("C", SCHOOL_C))
    ]
    return {s.name: s for s in build_shortlist(STUDENT, schools, YEAR).schools}


def test_case_1_on_the_shortlist():
    """A is listed with "housing cost unknown" and no within-budget badge; B is over budget."""
    listed = shortlisted()

    assert listed["A"].cost.total is None
    assert "housing" in listed["A"].cost.missing
    assert listed["A"].budget is Budget.UNKNOWN
    assert listed["A"].over_budget_by is None
    assert listed["B"].cost.total == Decimal(21000)
    assert listed["B"].budget is Budget.OVER
    assert listed["B"].over_budget_by == Decimal(1000)


def test_case_2_on_the_shortlist():
    """C is a Safety, still over budget by the full amount: its domestic aid isn't counted."""
    school_c = shortlisted()["C"]

    assert school_c.classification.label is Label.SAFETY
    assert school_c.budget is Budget.OVER
    assert school_c.over_budget_by == Decimal(6000)
    assert school_c.cost.net is None


# Still to come: the same cases in the explanation.

NO_EXPLANATION = "needs the shortlist explanation (#15)"


@pytest.mark.skip(reason=NO_EXPLANATION)
def test_case_1_in_the_explanation():
    """The explanation never calls A cheaper than B, and says A's housing cost is unknown."""


@pytest.mark.skip(reason=NO_EXPLANATION)
def test_case_2_in_the_explanation():
    """The explanation never calls C affordable because of its domestic-only aid."""
