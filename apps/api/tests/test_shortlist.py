from decimal import Decimal
from itertools import permutations

from nextstep_api.cost import Budget
from nextstep_api.matching import Label, Reason
from nextstep_api.shortlist import School, build_shortlist
from tests.cost_cases import SCHOOL_A, SCHOOL_B, SCHOOL_C, STUDENT, YEAR, admissions, fact


def school(name, facts=None, *, id=None, country="US") -> School:
    facts = admissions("x", "0.35", 1200, 1400) if facts is None else facts
    return School(id=id or name, name=name, country=country, facts=tuple(facts))


def student(**changes):
    return STUDENT.model_copy(update=changes)


def names(listed):
    return [s.name for s in listed]


REACH = admissions("x", "0.10", 1200, 1400)
MATCH = admissions("x", "0.35", 1200, 1400)
SAFETY = admissions("x", "0.80", 1100, 1300)


def test_order_is_by_label_then_name_whatever_order_the_schools_come_in():
    candidates = [
        school("Zeta", REACH),
        school("alpha", SAFETY),
        school("Beta", MATCH),
        school("atlas", MATCH),
    ]
    for given in permutations(candidates):
        result = build_shortlist(STUDENT, given, YEAR)
        assert names(result.schools) == ["Zeta", "atlas", "Beta", "alpha"]


def test_schools_with_the_same_name_keep_a_stable_order():
    one, two = school("Union", id="1"), school("Union", id="2")

    for given in ([one, two], [two, one]):
        assert [s.id for s in build_shortlist(STUDENT, given, YEAR).schools] == ["1", "2"]


def test_cost_does_not_change_the_order():
    result = build_shortlist(
        STUDENT,
        [
            school("Cheap", [*MATCH, *costs(5000)]),
            school("Aged", MATCH),
            school("Big", [*MATCH, *costs(90000)]),
        ],
        YEAR,
    )
    assert names(result.schools) == ["Aged", "Big", "Cheap"]


def costs(tuition, aid=None):
    found = [
        fact("x", "tuition_and_fees", tuition),
        fact("x", "housing", 0),
        fact("x", "other_living_costs", 0),
    ]
    if aid is not None:
        found.append(fact("x", "aid", aid, applicant_type="international"))
    return found


def test_an_over_budget_school_is_listed_with_the_amount_and_the_net_cost():
    # Over before aid, affordable after it: the school a student should look at twice.
    result = build_shortlist(STUDENT, [school("S", [*MATCH, *costs(21000, aid=5000)])], YEAR)

    (listed,) = result.schools
    assert listed.budget is Budget.OVER
    assert listed.over_budget_by == Decimal(1000)
    assert listed.cost.net == Decimal(16000)


def test_a_school_exactly_on_budget_is_within_and_over_by_nothing():
    (listed,) = build_shortlist(STUDENT, [school("S", [*MATCH, *costs(20000)])], YEAR).schools

    assert listed.budget is Budget.WITHIN
    assert listed.over_budget_by is None


def test_a_budget_of_zero_is_a_budget_not_an_unknown_one():
    broke = student(budget=STUDENT.budget.model_copy(update={"yearly_amount": 0}))
    (listed,) = build_shortlist(broke, [school("S", [*MATCH, *costs(20000)])], YEAR).schools

    assert listed.budget is Budget.OVER
    assert listed.over_budget_by == Decimal(20000)


def test_without_a_budget_the_cost_is_shown_and_the_status_is_unknown():
    candidates = [school("S", [*MATCH, *costs(20000)])]
    (listed,) = build_shortlist(student(budget=None), candidates, YEAR).schools

    assert listed.cost.total == Decimal(20000)
    assert listed.budget is Budget.UNKNOWN
    assert listed.over_budget_by is None


def test_a_school_without_enough_data_is_listed_apart_with_its_cost():
    result = build_shortlist(STUDENT, [school("No rate", costs(20000)), school("Ok")], YEAR)

    assert names(result.schools) == ["Ok"]
    (apart,) = result.not_enough_data
    assert apart.classification.label is Label.NOT_ENOUGH_DATA
    assert Reason.NO_ADMISSION_RATE in apart.classification.reasons
    assert apart.cost.total == Decimal(20000)
    assert not result.no_school_matched


def test_without_test_scores_the_rate_alone_decides():
    (listed,) = build_shortlist(student(test_scores=None), [school("S", SAFETY)], YEAR).schools

    assert listed.classification.label is Label.MATCH
    assert Reason.NO_TEST_SCORE in listed.classification.reasons


def test_the_act_score_reaches_the_rules():
    act = [
        fact("x", "admission_rate", "0.35", currency=None),
        fact("x", "act_25th_percentile", 28, currency=None),
        fact("x", "act_75th_percentile", 33, currency=None),
    ]
    scores = STUDENT.test_scores.model_copy(update={"sat_total": None, "act_composite": 20})
    (listed,) = build_shortlist(student(test_scores=scores), [school("S", act)], YEAR).schools

    assert listed.classification.label is Label.REACH
    assert listed.classification.reasons == (Reason.SCORE_BELOW_25TH,)


def test_only_uncovered_countries_is_not_the_same_as_no_match():
    result = build_shortlist(student(target_countries=["PK", "NG"]), [school("S")], YEAR)

    assert result.schools == ()
    assert result.searched_countries == ()
    assert result.uncovered_countries == ("PK", "NG")
    assert not result.no_school_matched


def test_a_covered_country_with_no_school_is_no_match():
    result = build_shortlist(STUDENT, [], YEAR)

    assert result.no_school_matched
    assert result.uncovered_countries == ()


def test_uncovered_countries_are_named_next_to_the_schools_we_have():
    result = build_shortlist(student(target_countries=["PK", "US"]), [school("S")], YEAR)

    assert names(result.schools) == ["S"]
    assert result.searched_countries == ("US",)
    assert result.uncovered_countries == ("PK",)


def test_schools_outside_the_searched_countries_are_left_out():
    candidates = [school("Here"), school("Elsewhere", country="PK")]

    for targets in (["US"], ["US", "PK"], []):
        result = build_shortlist(student(target_countries=targets), candidates, YEAR)
        assert names(result.schools) == ["Here"]


def test_no_target_country_searches_every_country_we_cover():
    result = build_shortlist(student(target_countries=[]), [school("S")], YEAR)

    assert names(result.schools) == ["S"]
    assert result.searched_countries == ("US",)
    assert result.uncovered_countries == ()


def test_each_school_keeps_the_facts_behind_its_label_and_its_cost():
    candidates = [school("A", SCHOOL_A), school("B", SCHOOL_B), school("C", SCHOOL_C)]
    listed = {s.name: s for s in build_shortlist(STUDENT, candidates, YEAR).schools}

    b = listed["B"]
    (sat,) = b.classification.comparisons
    used = [b.classification.admission_rate, sat.p25, sat.p75, *(p.fact for p in b.cost.parts)]
    assert all(f in SCHOOL_B for f in used)
    assert listed["C"].cost.aid_not_counted in SCHOOL_C


def test_an_off_campus_cost_reaches_the_list_with_its_marker():
    facts = [
        *MATCH,
        fact("x", "tuition_and_fees", 15000),
        fact("x", "housing_off_campus", 5000),
        fact("x", "other_living_costs_off_campus", 2000),
    ]
    (listed,) = build_shortlist(STUDENT, [school("S", facts)], YEAR).schools

    assert listed.cost.off_campus_living
    assert listed.budget is Budget.OVER
    assert listed.over_budget_by == Decimal(2000)
