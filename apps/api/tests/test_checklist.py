import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import permutations
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from nextstep_api.checklist import (
    Checklist,
    Deadline,
    NoDate,
    PlannedSchool,
    Requirement,
    Round,
    TaskKind,
    build_checklist,
)

YEAR = "2027-28"
LAST_YEAR = "2026-27"
NOW = datetime(2027, 10, 27, 15, tzinfo=UTC)
TODAY = NOW.date()
FETCHED = datetime(2027, 9, 1, tzinfo=UTC)
ED, ED2, REGULAR = Round("early_decision"), Round("early_decision", 2), Round("regular")


def deadline(due_on=date(2027, 11, 1), **changes) -> Deadline:
    row = Deadline(
        round=REGULAR,
        status="known" if due_on else "unknown",
        due_on=due_on,
        time_zone="America/New_York" if due_on else None,
        academic_year=YEAR,
        source_url="https://s.example.edu/deadlines",
        fetched_at=FETCHED,
    )
    return replace(row, **changes)


def requirement(name="TOEFL iBT", **changes) -> Requirement:
    row = Requirement(
        requirement_type="test",
        name=name,
        language="en",
        applicant_type="international",
        status="known",
        minimum_score=None,
        academic_year=YEAR,
        source_url="https://s.example.edu/requirements",
        fetched_at=FETCHED,
    )
    return replace(row, **changes)


def school(*rows, name="S", id=None, round=None) -> PlannedSchool:
    return PlannedSchool(
        id=id or name,
        name=name,
        requirements=tuple(r for r in rows if isinstance(r, Requirement)),
        deadlines=tuple(r for r in rows if isinstance(r, Deadline)),
        round=round,
    )


def build(*schools, now=NOW) -> Checklist:
    return build_checklist(schools, YEAR, now)


def everything(result):
    return [*result.this_week, *result.later, *result.no_date, *result.passed]


def only(result, kind=TaskKind.APPLICATION):
    (task,) = [t for t in everything(result) if t.kind is kind]
    return task


@pytest.mark.parametrize(
    ("days", "group"),
    [(-1, "passed"), (0, "this_week"), (6, "this_week"), (7, "later")],
)
def test_the_week_is_today_and_the_next_six_days(days, group):
    result = build(school(deadline(TODAY + timedelta(days=days))))

    (task,) = getattr(result, group)
    assert task.due.days_left == days
    assert len(everything(result)) == 1


def test_days_are_counted_where_the_school_is():
    # 03:00 UTC on the 2nd: still the 1st in New York, already the 2nd in Tokyo.
    now = datetime(2027, 11, 2, 3, tzinfo=UTC)
    new_york = school(deadline(), name="NY")
    tokyo = school(deadline(time_zone="Asia/Tokyo"), name="Tokyo")

    result = build(new_york, tokyo, now=now)

    assert [(t.school_id, t.due.days_left) for t in result.this_week] == [("NY", 0)]
    assert [(t.school_id, t.due.days_left) for t in result.passed] == [("Tokyo", -1)]


def test_now_without_a_time_zone_is_refused():
    with pytest.raises(ValueError, match="time zone"):
        build(school(deadline()), now=datetime(2027, 10, 27))


def test_an_earlier_cycles_date_is_never_used():
    row = deadline(date(2027, 11, 1), academic_year=LAST_YEAR)
    result = build(school(row))

    (task,) = result.no_date
    assert task.due.on is None and task.due.days_left is None
    assert task.due.no_date is NoDate.EARLIER_CYCLE_ONLY
    assert task.due.source.academic_year == LAST_YEAR


def test_a_later_cycles_date_is_ignored():
    due = only(build(school(deadline(academic_year="2028-29")))).due
    assert (due.no_date, due.source) == (NoDate.UNKNOWN, None)


def test_a_date_withdrawn_this_cycle_does_not_bring_back_the_earlier_one():
    due = only(build(school(deadline(None), deadline(academic_year=LAST_YEAR)))).due
    assert due.no_date is NoDate.UNKNOWN
    assert due.source.academic_year == YEAR


def test_a_calendar_year_is_the_same_cycle():
    assert only(build(school(deadline(academic_year="2027")))).due.on == date(2027, 11, 1)


@pytest.mark.parametrize("zone", [None, "", "Not/AZone", "../etc/passwd", "America"])
def test_a_date_without_a_real_time_zone_counts_as_unknown(zone):
    result = build(school(deadline(time_zone=zone)), school(deadline(), name="Good"))

    assert [(t.school_id, t.due.no_date) for t in result.no_date] == [("S", NoDate.UNKNOWN)]
    assert [t.school_id for t in result.this_week] == ["Good"]


def test_rolling_has_no_date_unless_the_school_gives_a_last_day():
    rolling = Round("rolling")
    open_ended = deadline(None, round=rolling, status="known")
    assert only(build(school(open_ended))).due.no_date is NoDate.ROLLING
    assert only(build(school(replace(open_ended, status="unknown")))).due.no_date is NoDate.UNKNOWN
    assert only(build(school(deadline(round=rolling)))).due.on == date(2027, 11, 1)


def test_sources_that_disagree_are_flagged_and_the_latest_fetched_is_used():
    old = deadline(date(2027, 11, 1))
    new = deadline(
        date(2027, 11, 15), source_url="https://new.example.edu", fetched_at=FETCHED + WEEK
    )
    for rows in permutations([old, new]):
        due = only(build(school(*rows))).due
        assert (due.on, due.sources_disagree) == (date(2027, 11, 15), True)
        assert due.source.url == "https://new.example.edu"

    agreeing = only(build(school(old, replace(new, due_on=old.due_on)))).due
    assert agreeing.sources_disagree is False


WEEK = timedelta(days=7)


def test_an_unknown_row_does_not_hide_another_sources_date():
    newer = deadline(None, fetched_at=FETCHED + WEEK)
    assert only(build(school(deadline(), newer))).due.on == date(2027, 11, 1)


def test_requirements_are_due_with_the_only_round():
    task = only(build(school(deadline(), requirement())), TaskKind.TEST)

    assert task.due.on == date(2027, 11, 1)
    assert task.round == REGULAR
    assert task.source.url == "https://s.example.edu/requirements"
    assert task.due.source.url == "https://s.example.edu/deadlines"


def test_several_rounds_are_all_shown_and_requirements_wait_for_a_choice():
    rows = (deadline(round=ED), deadline(date(2028, 1, 5), round=REGULAR), requirement())
    undecided = build(school(*rows))

    assert [t.round for t in (*undecided.this_week, *undecided.later)] == [ED, REGULAR]
    waiting = only(undecided, TaskKind.TEST)
    assert (waiting.due.no_date, waiting.round) == (NoDate.ROUND_NOT_CHOSEN, None)

    chosen = build(school(*rows, round=REGULAR))
    assert [(t.kind, t.due.on) for t in everything(chosen)] == [
        (TaskKind.APPLICATION, date(2028, 1, 5)),
        (TaskKind.TEST, date(2028, 1, 5)),
    ]
    assert only(chosen, TaskKind.TEST).id == waiting.id


def test_requirements_are_due_with_the_only_round_left_after_early_decision_passes():
    rows = (deadline(round=ED), deadline(date(2028, 1, 1), round=REGULAR), requirement())

    # Early Decision is still a choice on its last day.
    last_day = build(school(*rows), now=datetime(2027, 11, 1, 15, tzinfo=UTC))
    assert only(last_day, TaskKind.TEST).due.no_date is NoDate.ROUND_NOT_CHOSEN

    result = build(school(*rows), now=datetime(2027, 11, 2, 15, tzinfo=UTC))
    assert [(t.kind, t.round) for t in result.passed] == [(TaskKind.APPLICATION, ED)]
    task = only(result, TaskKind.TEST)
    assert (task.round, task.due.on) == (REGULAR, date(2028, 1, 1))


def test_the_only_round_left_may_have_no_date():
    rows = (deadline(round=ED), deadline(None, round=REGULAR), requirement())
    task = only(build(school(*rows), now=datetime(2027, 11, 2, 15, tzinfo=UTC)), TaskKind.TEST)
    assert (task.round, task.due.no_date) == (REGULAR, NoDate.UNKNOWN)


def test_requirements_still_wait_when_several_rounds_are_left():
    rows = (
        deadline(round=ED),
        deadline(date(2028, 1, 1), round=ED2),
        deadline(date(2028, 1, 5), round=REGULAR),
        requirement(),
    )
    task = only(build(school(*rows), now=datetime(2027, 11, 2, 15, tzinfo=UTC)), TaskKind.TEST)
    assert (task.round, task.due.no_date) == (None, NoDate.ROUND_NOT_CHOSEN)


def test_early_decision_one_and_two_are_different_rounds():
    rows = (deadline(round=ED), deadline(date(2028, 1, 5), round=ED2))
    assert only(build(school(*rows, round=ED2))).due.on == date(2028, 1, 5)
    assert len({t.id for t in everything(build(school(*rows)))}) == 2


def test_a_round_not_published_yet_this_cycle_is_still_shown():
    # Otherwise Early Decision would look like the only round, and set every date.
    rows = (deadline(round=ED), deadline(round=REGULAR, academic_year=LAST_YEAR), requirement())
    result = build(school(*rows))

    assert [t.round for t in result.this_week] == [ED]
    assert [t.due.no_date for t in result.no_date] == [
        NoDate.EARLIER_CYCLE_ONLY,
        NoDate.ROUND_NOT_CHOSEN,
    ]


def test_a_chosen_round_we_know_nothing_about_has_no_date():
    due = only(build(school(deadline(round=ED), round=REGULAR))).due
    assert (due.no_date, due.source) == (NoDate.UNKNOWN, None)


def test_a_school_we_know_nothing_about_still_has_its_application_task():
    result = build(school())

    (task,) = result.no_date
    assert (task.kind, task.round, task.due.no_date) == (
        TaskKind.APPLICATION,
        None,
        NoDate.UNKNOWN,
    )
    assert result.requirements_unknown == ("S",)


def test_domestic_requirements_are_left_out():
    result = build(school(requirement("FAFSA", applicant_type="domestic")))
    assert [t.kind for t in everything(result)] == [TaskKind.APPLICATION]
    assert result.requirements_unknown == ("S",)


def test_international_wins_over_any_and_known_over_unknown():
    def score(value, **changes):
        status = "known" if value else "unknown"
        return requirement(
            requirement_type="minimum_score", minimum_score=value, status=status, **changes
        )

    newer = FETCHED + WEEK
    everyone = score(80, applicant_type="any", fetched_at=newer)
    for rows in permutations([everyone, score(100)]):
        assert only(build(school(*rows)), TaskKind.MINIMUM_SCORE).minimum_score == 100
    for rows in permutations([everyone, score(None)]):
        assert only(build(school(*rows)), TaskKind.MINIMUM_SCORE).minimum_score == 80

    unknown = only(build(school(score(None))), TaskKind.MINIMUM_SCORE)
    assert (unknown.minimum_score, unknown.confirmed) == (None, False)


def test_requirements_use_the_latest_cycle_of_each_type_and_say_when_it_is_old():
    result = build(
        school(
            requirement("TOEFL iBT"),
            requirement("SAT", academic_year=LAST_YEAR),
            requirement("Transcript", requirement_type="document", academic_year=LAST_YEAR),
            requirement("IELTS", academic_year="2028-29"),
        )
    )
    found = [(t.name, t.from_earlier_cycle) for t in everything(result) if t.name]
    assert found == [("Transcript", True), ("TOEFL iBT", False)]


def test_a_requirement_from_two_sources_is_one_task():
    twice = (requirement("TOEFL iBT"), requirement("toefl ibt", source_url="https://x.example.edu"))
    only(build(school(*twice)), TaskKind.TEST)


def test_ids_survive_a_new_date_and_order_ignores_the_input():
    a, b = school(deadline(), requirement(), name="A"), school(deadline(), name="B")
    assert build(a, b) == build(b, a)

    moved = school(deadline(date(2027, 11, 20)), requirement(), name="A")
    assert [t.id for t in everything(build(a))] == [t.id for t in everything(build(moved))]


def test_groups_are_sorted_by_date_then_school():
    day = timedelta(days=1)
    result = build(
        school(deadline(TODAY + 2 * day), name="zeta"),
        school(deadline(TODAY + 2 * day), name="Alpha"),
        school(deadline(TODAY + day), name="Mid"),
    )
    assert [t.school_name for t in result.this_week] == ["Mid", "Alpha", "zeta"]


def test_the_documented_response_is_what_the_code_gives():
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    example = readme.split("<!-- checklist example -->")[1].split("```json")[1].split("```")[0]

    result = build(
        PlannedSchool(
            id="1",
            name="Example University",
            requirements=(requirement(),),
            deadlines=(deadline(),),
        ),
        PlannedSchool(id="2", name="Sample College"),
    )
    given = TypeAdapter(Checklist).dump_python(result, mode="json")
    documented = json.loads(example)
    # The example leaves out the second task of the week, which has the same shape.
    given["this_week"] = given["this_week"][1:]
    assert documented == given
