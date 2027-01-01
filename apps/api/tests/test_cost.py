from datetime import UTC, datetime
from decimal import Decimal

import pytest

from nextstep_api.cost import Budget, budget_status, cheaper, yearly_cost
from nextstep_api.facts import Fact

YEAR = "2026-27"
FETCHED = datetime(2026, 12, 1, tzinfo=UTC)


def fact(field, value, *, applicant_type="any", status=None, currency="USD", **kwargs) -> Fact:
    known = value is not None if status is None else status == "known"
    return Fact(
        field=field,
        status="known" if known else "unknown",
        value=Decimal(value) if value is not None else None,
        currency=currency if known else None,
        applicant_type=applicant_type,
        academic_year=kwargs.get("academic_year", YEAR),
        source_url=kwargs.get("source_url", "https://example.edu/costs"),
        fetched_at=kwargs.get("fetched_at", FETCHED),
    )


def full(**overrides) -> list[Fact]:
    values = {"tuition": 30000, "required_fees": 2000, "housing": 12000, "other_living_costs": 3000}
    values.update(overrides)
    return [fact(name, value) for name, value in values.items() if value is not ...]


def test_the_total_adds_the_four_parts():
    cost = yearly_cost(full(), YEAR)
    assert cost.total == Decimal(47000)
    assert cost.currency == "USD"
    assert cost.missing == ()
    assert [p.name for p in cost.parts] == [
        "tuition",
        "required_fees",
        "housing",
        "other_living_costs",
    ]


def test_a_missing_part_makes_the_total_unknown_and_is_named():
    cost = yearly_cost(full(housing=...), YEAR)
    assert cost.total is None
    assert not cost.known
    assert cost.missing == ("housing",)


def test_a_value_stored_as_unknown_counts_as_missing():
    facts = [*full(housing=...), fact("housing", None, status="unknown")]
    assert yearly_cost(facts, YEAR).missing == ("housing",)


def test_unknown_is_never_zero_even_when_the_other_parts_fit_a_budget():
    cost = yearly_cost(full(tuition=1000, required_fees=0, other_living_costs=...), YEAR)
    assert cost.total is None
    assert budget_status(cost, Decimal(100000), "USD") is Budget.UNKNOWN


def test_tuition_and_fees_replace_both_parts_and_are_never_added():
    facts = [*full(tuition=..., required_fees=...), fact("tuition_and_fees", 32000)]
    cost = yearly_cost(facts, YEAR)
    assert [p.name for p in cost.parts][0] == "tuition_and_fees"
    assert cost.total == Decimal(47000)


def test_separate_tuition_and_fees_win_over_the_combined_amount():
    facts = [*full(), fact("tuition_and_fees", 99999)]
    cost = yearly_cost(facts, YEAR)
    assert "tuition_and_fees" not in [p.name for p in cost.parts]
    assert cost.total == Decimal(47000)


def test_the_combined_amount_is_not_added_to_known_fees():
    # Tuition missing, fees and the combined amount known: the combined amount stands for
    # both, and the fees are not added on top.
    facts = [*full(tuition=...), fact("tuition_and_fees", 32000)]
    cost = yearly_cost(facts, YEAR)
    assert [p.name for p in cost.parts] == [
        "tuition_and_fees",
        "housing",
        "other_living_costs",
    ]
    assert cost.total == Decimal(47000)


def test_a_combined_amount_for_any_applicant_never_replaces_international_tuition():
    # International tuition known, fees missing, the combined amount published only for any
    # applicant: that amount may leave out what international students pay, so it is not
    # used, and the fees stay missing.
    facts = [
        *full(tuition=..., required_fees=...),
        fact("tuition", 30000, applicant_type="international"),
        fact("tuition_and_fees", 9000),
    ]
    cost = yearly_cost(facts, YEAR)
    assert cost.total is None
    assert cost.missing == ("required_fees",)
    assert budget_status(cost, Decimal(40000), "USD") is Budget.UNKNOWN


def test_a_combined_amount_for_international_students_wins_over_parts_for_any_applicant():
    facts = [*full(), fact("tuition_and_fees", 41000, applicant_type="international")]
    cost = yearly_cost(facts, YEAR)
    assert [p.name for p in cost.parts][0] == "tuition_and_fees"
    assert cost.total == Decimal(56000)


def test_the_published_total_never_fills_a_missing_part():
    facts = [*full(housing=...), fact("cost_of_attendance", 47000)]
    cost = yearly_cost(facts, YEAR)
    assert cost.total is None
    assert cost.missing == ("housing",)


def test_an_international_value_wins_over_one_for_any_applicant():
    facts = [*full(), fact("tuition", 41000, applicant_type="international")]
    assert yearly_cost(facts, YEAR).total == Decimal(58000)


def test_an_unknown_international_value_falls_back_to_the_one_for_any_applicant():
    facts = [*full(), fact("housing", None, applicant_type="international", status="unknown")]
    cost = yearly_cost(facts, YEAR)
    assert cost.missing == ()
    assert cost.parts[2].fact.applicant_type == "any"


def test_a_domestic_value_is_never_used():
    facts = [*full(tuition=...), fact("tuition", 9000, applicant_type="domestic")]
    cost = yearly_cost(facts, YEAR)
    assert cost.total is None
    assert cost.missing == ("tuition",)


def test_the_most_recently_fetched_source_wins():
    later = datetime(2026, 12, 20, tzinfo=UTC)
    facts = [
        *full(housing=...),
        fact("housing", 11000, source_url="https://a.example/costs"),
        fact("housing", 12500, source_url="https://b.example/costs", fetched_at=later),
    ]
    cost = yearly_cost(facts, YEAR)
    assert cost.parts[2].fact.source_url == "https://b.example/costs"
    assert cost.total == Decimal(47500)


def test_only_the_latest_cohort_at_or_before_the_requested_cycle_counts():
    facts = [
        *full(housing=...),
        fact("housing", 11000, academic_year="2025-26"),
        fact("housing", 12000, academic_year=YEAR),
        fact("housing", 99999, academic_year="2027-28"),
    ]
    cost = yearly_cost(facts, YEAR)
    assert cost.total == Decimal(47000)
    assert cost.parts[2].fact.academic_year == YEAR


def test_too_old_cost_part_counts_as_unknown_not_an_understated_total():
    # Review point on PR #33: tuition for 2025-26 plus housing from 2017-18 used to total
    # $39,000 and report "within budget" for a $40,000 budget. Ancient parts count as missing.
    facts = [
        fact("tuition_and_fees", 32000, academic_year="2025-26"),
        fact("housing", 7000, academic_year="2017-18"),
        fact("other_living_costs", 3000, academic_year="2025-26"),
    ]
    cost = yearly_cost(facts, "2025-26")
    assert cost.total is None
    assert cost.missing == ("housing",)
    assert budget_status(cost, Decimal(40000), "USD") is Budget.UNKNOWN
    assert cheaper(cost, yearly_cost(full(), "2025-26")) is None


def test_cost_part_within_lag_window_is_still_used_with_its_real_cohort_year():
    facts = [
        fact("tuition_and_fees", 32000, academic_year="2025-26"),
        fact("housing", 11000, academic_year="2022-23"),  # 3 cohort years before 2025-26
        fact("other_living_costs", 3000, academic_year="2025-26"),
    ]
    cost = yearly_cost(facts, "2025-26")
    assert cost.total == Decimal(46000)
    assert cost.parts[1].fact.academic_year == "2022-23"
    assert budget_status(cost, Decimal(46000), "USD") is Budget.WITHIN


def test_amounts_in_several_currencies_are_not_added():
    facts = [*full(housing=...), fact("housing", 9000, currency="EUR")]
    cost = yearly_cost(facts, YEAR)
    assert cost.missing == ()
    assert cost.total is None
    # Nothing is missing, so the explanation needs another reason for the unknown total.
    assert cost.currency_mismatch
    assert budget_status(cost, Decimal(100000), "USD") is Budget.UNKNOWN


def test_parts_in_one_currency_are_no_currency_mismatch():
    assert not yearly_cost(full(), YEAR).currency_mismatch
    assert not yearly_cost(full(housing=...), YEAR).currency_mismatch


def test_a_known_amount_without_a_currency_counts_as_missing():
    # The catalog refuses such a row (ADR 0003), but a bad row mapping must not give a total
    # that can be ranked: an amount with no currency can't be added or compared.
    facts = [*full(housing=...), fact("housing", 9000, currency=None)]
    cost = yearly_cost(facts, YEAR)
    assert cost.missing == ("housing",)
    assert cost.total is None
    assert cost.currency is None
    assert cheaper(cost, yearly_cost(full(), YEAR)) is None


def test_aid_without_a_currency_is_not_subtracted():
    facts = [*full(), fact("aid", 10000, applicant_type="international", currency=None)]
    cost = yearly_cost(facts, YEAR)
    assert not cost.international_aid.known
    assert cost.net is None


def test_aid_in_another_currency_is_not_subtracted_and_says_why():
    facts = [*full(), fact("aid", 10000, applicant_type="international", currency="EUR")]
    cost = yearly_cost(facts, YEAR)
    assert cost.total == Decimal(47000)
    assert cost.net is None
    # Nothing is missing and the parts share one currency: this is the reason net is unknown.
    assert cost.missing == ()
    assert not cost.currency_mismatch
    assert cost.aid_currency_mismatch


def test_aid_in_the_currency_of_the_total_is_no_aid_currency_mismatch():
    facts = [*full(), fact("aid", 10000, applicant_type="international")]
    assert not yearly_cost(facts, YEAR).aid_currency_mismatch
    assert not yearly_cost(full(), YEAR).aid_currency_mismatch


def test_international_aid_is_shown_apart_and_subtracted_in_net():
    facts = [*full(), fact("aid", 10000, applicant_type="international")]
    cost = yearly_cost(facts, YEAR)
    assert cost.total == Decimal(47000)
    assert cost.international_aid.amount == Decimal(10000)
    assert cost.net == Decimal(37000)
    assert cost.aid_not_counted is None


def test_aid_larger_than_the_total_brings_net_to_zero_not_below():
    facts = [*full(), fact("aid", 60000, applicant_type="international")]
    cost = yearly_cost(facts, YEAR)
    assert cost.international_aid.amount == Decimal(60000)
    assert cost.net == Decimal(0)


def test_domestic_aid_is_named_but_never_lowers_the_cost():
    facts = [*full(), fact("aid", 10000, applicant_type="domestic")]
    cost = yearly_cost(facts, YEAR)
    assert not cost.international_aid.known
    assert cost.net is None
    assert cost.aid_not_counted is not None
    assert cost.aid_not_counted.applicant_type == "domestic"


def test_aid_for_any_applicant_is_not_counted_for_an_international_student():
    facts = [*full(), fact("aid", 10000, applicant_type="any")]
    cost = yearly_cost(facts, YEAR)
    assert cost.net is None
    assert cost.aid_not_counted.applicant_type == "any"


def test_net_is_unknown_when_the_total_is():
    facts = [*full(housing=...), fact("aid", 10000, applicant_type="international")]
    assert yearly_cost(facts, YEAR).net is None


def test_budget_is_compared_before_aid():
    facts = [*full(), fact("aid", 10000, applicant_type="international")]
    cost = yearly_cost(facts, YEAR)
    assert budget_status(cost, Decimal(40000), "USD") is Budget.OVER
    assert budget_status(cost, Decimal(47000), "USD") is Budget.WITHIN


def test_budget_is_unknown_without_a_budget_or_in_another_currency():
    cost = yearly_cost(full(), YEAR)
    assert budget_status(cost, None, "USD") is Budget.UNKNOWN
    assert budget_status(cost, Decimal(50000), "EUR") is Budget.UNKNOWN


def test_a_school_with_a_missing_part_is_never_called_cheaper():
    # The first test case of docs/architecture.md, at the level of the cost model.
    school_a = yearly_cost(
        [fact("tuition_and_fees", 18000), fact("other_living_costs", None, status="unknown")],
        YEAR,
    )
    school_b = yearly_cost(
        [fact("tuition_and_fees", 16000), fact("housing", 0), fact("other_living_costs", 5000)],
        YEAR,
    )
    assert school_b.total == Decimal(21000)
    assert budget_status(school_b, Decimal(20000), "USD") is Budget.OVER
    assert budget_status(school_a, Decimal(20000), "USD") is Budget.UNKNOWN
    assert "housing" in school_a.missing
    assert cheaper(school_a, school_b) is None


def test_cheaper_names_the_cheaper_school_or_nothing_when_equal():
    low = yearly_cost(full(tuition=20000), YEAR)
    high = yearly_cost(full(), YEAR)
    assert cheaper(low, high) is low
    assert cheaper(high, low) is low
    assert cheaper(high, high) is None


# Off-campus estimates, for schools without complete on-campus figures (#47).


def off_campus(housing=10000, other=4000, **kwargs) -> list[Fact]:
    values = {"housing_off_campus": housing, "other_living_costs_off_campus": other}
    return [fact(name, value, **kwargs) for name, value in values.items() if value is not ...]


def test_off_campus_figures_change_nothing_when_the_on_campus_ones_are_complete():
    assert yearly_cost([*full(), *off_campus()], YEAR) == yearly_cost(full(), YEAR)
    assert not yearly_cost(full(), YEAR).off_campus_living


def test_a_complete_off_campus_pair_gives_a_total_that_says_so():
    facts = [*full(housing=..., other_living_costs=...), *off_campus()]
    cost = yearly_cost(facts, YEAR)
    assert cost.total == Decimal(46000)
    assert cost.missing == ()
    assert cost.off_campus_living
    # The parts keep their names; the source behind each is the off-campus fact.
    assert [(p.name, p.fact.field) for p in cost.parts[2:]] == [
        ("housing", "housing_off_campus"),
        ("other_living_costs", "other_living_costs_off_campus"),
    ]
    assert budget_status(cost, Decimal(46000), "USD") is Budget.WITHIN


@pytest.mark.parametrize("missing", ["housing", "other_living_costs"])
def test_on_campus_and_off_campus_parts_are_never_mixed(missing):
    # One on-campus part is known: the off-campus pair still replaces both.
    cost = yearly_cost([*full(**{missing: ...}), *off_campus()], YEAR)
    assert cost.total == Decimal(46000)
    assert all(p.fact.field.endswith("_off_campus") for p in cost.parts[2:])


@pytest.mark.parametrize("half", [{"housing": ...}, {"other": ...}])
def test_half_an_off_campus_pair_is_not_used(half):
    cost = yearly_cost([*full(housing=...), *off_campus(**half)], YEAR)
    assert cost.total is None
    assert cost.missing == ("housing",)
    assert not cost.off_campus_living


@pytest.mark.parametrize(
    "unusable",
    [{"academic_year": "2017-18"}, {"currency": None}, {"applicant_type": "domestic"}],
)
def test_off_campus_figures_follow_the_same_rules_as_every_other_part(unusable):
    facts = [*full(housing=..., other_living_costs=...), *off_campus(**unusable)]
    cost = yearly_cost(facts, YEAR)
    assert cost.total is None
    assert cost.missing == ("housing", "other_living_costs")
    assert not cost.off_campus_living


def test_too_old_on_campus_figures_give_way_to_recent_off_campus_ones():
    old = [fact(name, 1, academic_year="2017-18") for name in ("housing", "other_living_costs")]
    facts = [*full(housing=..., other_living_costs=...), *old, *off_campus()]
    cost = yearly_cost(facts, YEAR)
    assert cost.total == Decimal(46000)
    assert cost.off_campus_living


def test_an_off_campus_pair_does_not_hide_missing_tuition():
    facts = [*full(tuition=..., housing=..., other_living_costs=...), *off_campus()]
    cost = yearly_cost(facts, YEAR)
    assert cost.total is None
    assert cost.missing == ("tuition",)
