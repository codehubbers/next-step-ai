from datetime import UTC, datetime
from decimal import Decimal

from nextstep_api.cost import yearly_cost
from nextstep_api.facts import Fact
from nextstep_api.matching import Caveat, Label, Reason, Scores, classify

YEAR = "2026-27"
FETCHED = datetime(2026, 12, 1, tzinfo=UTC)


def fact(
    field,
    value,
    *,
    applicant_type="any",
    status=None,
    academic_year=YEAR,
    source_url="https://collegescorecard.ed.gov/school/?123",
    currency=None,
) -> Fact:
    known = value is not None if status is None else status == "known"
    return Fact(
        field=field,
        status="known" if known else "unknown",
        value=Decimal(str(value)) if value is not None else None,
        currency=currency if known else None,
        applicant_type=applicant_type,
        academic_year=academic_year,
        source_url=source_url,
        fetched_at=FETCHED,
    )


def school(rate=0.35, sat=(1200, 1400), act=None) -> list[Fact]:
    facts = []
    if rate is not None:
        facts.append(fact("admission_rate", rate))
    if sat:
        facts += [fact("sat_25th_percentile", sat[0]), fact("sat_75th_percentile", sat[1])]
    if act:
        facts += [fact("act_25th_percentile", act[0]), fact("act_75th_percentile", act[1])]
    return facts


def label(scores, facts):
    return classify(scores, facts, YEAR)


SAT_1300 = Scores(sat_total=1300)


def test_a_low_admission_rate_is_a_reach_whatever_the_score():
    c = label(Scores(sat_total=1600), school(rate=0.12))
    assert c.label is Label.REACH
    assert c.reasons == (Reason.RATE_UNDER_REACH,)


def test_a_score_below_the_25th_percentile_is_a_reach_even_where_most_get_in():
    # The deliberate "or": a 70% admission rate does not save a score below the range.
    c = label(Scores(sat_total=1100), school(rate=0.7))
    assert c.label is Label.REACH
    assert c.reasons == (Reason.SCORE_BELOW_25TH,)


def test_both_reach_reasons_are_kept():
    c = label(Scores(sat_total=1100), school(rate=0.1))
    assert c.reasons == (Reason.RATE_UNDER_REACH, Reason.SCORE_BELOW_25TH)


def test_exactly_20_percent_is_not_a_reach():
    assert label(SAT_1300, school(rate=0.2)).label is Label.MATCH


def test_a_score_exactly_at_the_25th_percentile_is_not_a_reach():
    c = label(Scores(sat_total=1200), school(rate=0.35))
    assert c.label is Label.MATCH
    assert Reason.SCORE_BELOW_25TH not in c.reasons


def test_safety_needs_the_rate_and_the_score_at_the_75th_percentile():
    c = label(Scores(sat_total=1400), school(rate=0.5))
    assert c.label is Label.SAFETY
    assert c.reasons == (Reason.RATE_AND_SCORE_SAFE,)


def test_a_high_rate_with_a_middle_score_is_a_match():
    assert label(SAT_1300, school(rate=0.8)).label is Label.MATCH


def test_a_top_score_with_a_middle_rate_is_a_match():
    assert label(Scores(sat_total=1550), school(rate=0.45)).label is Label.MATCH


def test_without_a_score_the_rate_alone_decides_and_safety_is_never_given():
    easy = label(None, school(rate=0.9))
    assert easy.label is Label.MATCH
    assert Reason.NO_TEST_SCORE in easy.reasons
    hard = label(Scores(), school(rate=0.1))
    assert hard.label is Label.REACH
    assert hard.reasons == (Reason.RATE_UNDER_REACH, Reason.NO_TEST_SCORE)


def test_no_admission_rate_is_not_enough_data():
    c = label(SAT_1300, school(rate=None))
    assert c.label is Label.NOT_ENOUGH_DATA
    assert c.reasons == (Reason.NO_ADMISSION_RATE,)


def test_a_rate_stored_as_unknown_is_not_enough_data():
    facts = [*school(rate=None), fact("admission_rate", None, status="unknown")]
    assert label(SAT_1300, facts).label is Label.NOT_ENOUGH_DATA


def test_a_score_with_no_published_range_is_not_enough_data():
    c = label(SAT_1300, school(sat=None))
    assert c.label is Label.NOT_ENOUGH_DATA
    assert c.reasons == (Reason.NO_SCORE_RANGE,)


def test_both_missing_reasons_are_kept():
    c = label(SAT_1300, school(rate=None, sat=None))
    assert c.reasons == (Reason.NO_ADMISSION_RATE, Reason.NO_SCORE_RANGE)


def test_a_student_without_a_score_is_still_matched_where_no_range_is_published():
    assert label(None, school(sat=None)).label is Label.MATCH


def test_the_act_is_used_when_the_school_publishes_no_sat_range():
    c = label(Scores(sat_total=1300, act_composite=25), school(sat=None, act=(27, 32)))
    assert c.label is Label.REACH
    assert [comp.test for comp in c.comparisons] == ["act"]


def test_with_two_scores_one_below_the_range_is_enough_for_reach():
    c = label(Scores(sat_total=1450, act_composite=24), school(rate=0.6, act=(27, 32)))
    assert c.label is Label.REACH
    assert Reason.SCORE_BELOW_25TH in c.reasons


def test_with_two_scores_safety_needs_both_at_the_75th_percentile():
    both = school(rate=0.6, act=(27, 32))
    assert label(Scores(sat_total=1450, act_composite=33), both).label is Label.SAFETY
    assert label(Scores(sat_total=1450, act_composite=30), both).label is Label.MATCH


def test_no_safety_without_a_published_75th_percentile():
    facts = [fact("admission_rate", 0.8), fact("sat_25th_percentile", 1200)]
    assert label(Scores(sat_total=1590), facts).label is Label.MATCH


def test_the_25th_and_75th_percentiles_come_from_the_same_range():
    # An international 25th percentile with only an all-applicants 75th one: mixing them
    # gave a range of 1450 to 1400, and 1450 read as a Safety.
    facts = [
        fact("admission_rate", 0.6),
        fact("sat_75th_percentile", 1400),
        fact("sat_25th_percentile", 1450, applicant_type="international"),
    ]
    c = label(Scores(sat_total=1450), facts)
    assert c.comparisons[0].p75 is None
    assert c.label is Label.MATCH


def test_a_75th_percentile_from_another_source_is_not_mixed_in():
    facts = [
        fact("admission_rate", 0.6),
        fact("sat_25th_percentile", 1200, source_url="https://a.example/admissions"),
        fact("sat_75th_percentile", 1300, source_url="https://b.example/profile"),
    ]
    assert label(Scores(sat_total=1350), facts).label is Label.MATCH


def test_every_label_on_a_rate_for_all_applicants_says_so():
    for scores, facts in [
        (SAT_1300, school(rate=0.1)),
        (SAT_1300, school()),
        (Scores(sat_total=1500), school(rate=0.6)),
        (SAT_1300, school(rate=None)),
    ]:
        assert label(scores, facts).caveats == (Caveat.RATES_COVER_ALL_APPLICANTS,)


def test_an_international_rate_carries_no_all_applicants_caveat():
    facts = [*school(rate=None), fact("admission_rate", 0.3, applicant_type="international")]
    c = label(SAT_1300, facts)
    assert c.admission_rate.applicant_type == "international"
    assert c.caveats == ()


def test_the_label_keeps_the_facts_it_read():
    c = label(SAT_1300, school())
    assert c.admission_rate.value == Decimal("0.35")
    assert c.admission_rate.source_url.startswith("https://collegescorecard.ed.gov")
    assert c.comparisons[0].p25.value == Decimal(1200)


def test_only_the_latest_cohort_at_or_before_the_requested_cycle_counts():
    facts = [
        fact("admission_rate", 0.9, academic_year="2025-26"),
        fact("admission_rate", 0.35, academic_year=YEAR),
        fact("admission_rate", 0.01, academic_year="2027-28"),
    ]
    c = label(None, facts)
    assert c.admission_rate.value == Decimal("0.35")


def test_an_international_rate_wins_over_one_for_all_applicants():
    facts = [*school(rate=0.3), fact("admission_rate", 0.08, applicant_type="international")]
    assert label(SAT_1300, facts).label is Label.REACH


def test_scorecard_sat_sections_and_mixed_years_support_one_admission_cycle():
    facts = [
        fact("admission_rate", 0.6, academic_year="2024"),
        fact("sat_reading_25th_percentile", 600, academic_year="2024"),
        fact("sat_reading_75th_percentile", 700, academic_year="2024"),
        fact("sat_math_25th_percentile", 600, academic_year="2024"),
        fact("sat_math_75th_percentile", 700, academic_year="2024"),
        fact(
            "tuition_and_fees",
            50000,
            applicant_type="international",
            academic_year="2025-26",
            currency="USD",
        ),
        fact("housing", 15000, academic_year="2025-26", currency="USD"),
        fact("other_living_costs", 5000, academic_year="2025-26", currency="USD"),
    ]

    c = label(Scores(sat_total=1400), facts)
    assert c.label is Label.SAFETY
    assert c.comparisons[0].p25.value == Decimal(1200)
    assert c.comparisons[0].p75.value == Decimal(1400)
    assert c.comparisons[0].sums_sat_sections
    assert Caveat.SAT_RANGE_IS_APPROXIMATE in c.caveats

    cost = yearly_cost(facts, YEAR)
    assert cost.total == Decimal(70000)
    assert cost.parts[0].fact.academic_year == "2025-26"
    assert c.admission_rate.academic_year == "2024"


def test_sat_sections_from_different_sources_are_not_summed():
    facts = [
        fact("admission_rate", 0.6, academic_year="2024"),
        fact("sat_reading_25th_percentile", 600, academic_year="2024"),
        fact(
            "sat_math_25th_percentile",
            600,
            academic_year="2024",
            source_url="https://another.example/sat",
        ),
    ]
    c = label(SAT_1300, facts)
    assert c.label is Label.NOT_ENOUGH_DATA
    assert c.reasons == (Reason.NO_SCORE_RANGE,)
