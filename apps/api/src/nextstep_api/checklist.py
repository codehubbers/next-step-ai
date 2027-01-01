"""The checklist of a plan: what to do for each school, and what is due this week (issue #53).

Turns the `requirement` and `deadline` rows of the schools in a plan into tasks. Like the cost
model and the shortlist it is pure: it reads no database, calls no model, and is given the
current time, so the same input always gives the same checklist (ADR 0001).

- A task has a date only when the school published one for the plan's own admission cycle. An
  earlier cycle's date is never shown, not even as a guess: the task says why it has no date.
- "This week" is today and the six days after it, counted in the school's time zone.
- Every school has an application task, even when we know nothing about its deadlines, so a
  missing date is visible instead of silent (ADR 0003).
- A school's requirements are needed by its application deadline. When it has several rounds and
  the student hasn't chosen one, we don't choose for them: those tasks have no date yet. Rounds
  that have passed don't count, so the last one left sets the date.
- What a school asks of domestic applicants only is left out. What it asks of international
  applicants wins over what it asks of everyone.

Not here yet: how long each step takes (docs/applicant-view.md), tasks the catalog doesn't hold
such as recommendation letters, and ticking a task off, which needs saved plans. `Task.id` is
the same on every run, so a saved plan can refer to it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo

from nextstep_api.facts import ApplicantType, start_year

RoundName = Literal["early_decision", "early_action", "regular", "rolling", "other"]
RequirementType = Literal["test", "document", "minimum_score"]

# Today and the six days after it.
WEEK = timedelta(days=7)


@dataclass(frozen=True)
class Round:
    """An application round. The number is 2 for Early Decision II."""

    name: RoundName
    number: int = 1


@dataclass(frozen=True)
class Requirement:
    """A row of `catalog.requirement`."""

    requirement_type: RequirementType
    name: str
    language: str
    applicant_type: ApplicantType
    status: Literal["known", "unknown"]
    minimum_score: float | None
    academic_year: str
    source_url: str
    fetched_at: datetime


@dataclass(frozen=True)
class Deadline:
    """A row of `catalog.deadline`."""

    round: Round
    status: Literal["known", "unknown"]
    due_on: date | None
    time_zone: str | None  # IANA name, such as America/New_York.
    academic_year: str
    source_url: str
    fetched_at: datetime


@dataclass(frozen=True)
class PlannedSchool:
    """A school in the plan, and everything the catalog knows about applying to it."""

    id: str
    name: str
    requirements: tuple[Requirement, ...] = ()
    deadlines: tuple[Deadline, ...] = ()
    # The round the student applies in, or None until they choose.
    round: Round | None = None


class TaskKind(StrEnum):
    APPLICATION = "application"
    TEST = "test"
    DOCUMENT = "document"
    MINIMUM_SCORE = "minimum_score"


class NoDate(StrEnum):
    """Why a task has no date."""

    # No usable date: the source doesn't give one, or we have no row for it.
    UNKNOWN = "unknown"
    # We only have an earlier admission cycle's date, which is not this cycle's.
    EARLIER_CYCLE_ONLY = "earlier_cycle_only"
    # The school reads applications as they come.
    ROLLING = "rolling"
    # The school has several rounds and the student hasn't chosen one.
    ROUND_NOT_CHOSEN = "round_not_chosen"


@dataclass(frozen=True)
class Source:
    """Where something was published, and for which academic year."""

    url: str
    academic_year: str
    fetched_at: datetime


@dataclass(frozen=True)
class Due:
    """When a task is due: a date with its time zone and source, or the reason there is none."""

    on: date | None
    time_zone: str | None
    # Days from today in the school's time zone: 0 is today, negative is past.
    days_left: int | None
    no_date: NoDate | None
    # The page the date, or its absence, comes from. None when we have no row at all.
    source: Source | None
    # Other sources give another date for this round. The most recently fetched one is used, so
    # the student should check with the school.
    sources_disagree: bool = False


@dataclass(frozen=True)
class Task:
    id: str
    school_id: str
    school_name: str
    kind: TaskKind
    # The requirement as the school names it, in `language`. None for an application task, which
    # the page words itself from `round`.
    name: str | None
    language: str | None
    # The round this task is for. None while the student has to choose, or when none is known.
    round: Round | None
    minimum_score: float | None
    # False when the source doesn't say whether the school asks for it, or which score it wants.
    confirmed: bool
    # The requirement was published for an earlier cycle and may have changed.
    from_earlier_cycle: bool
    # Where the requirement comes from. An application task has only `due.source`.
    source: Source | None
    due: Due


@dataclass(frozen=True)
class Checklist:
    """Each task is in exactly one group."""

    academic_year: str
    this_week: tuple[Task, ...]  # By date, soonest first.
    later: tuple[Task, ...]  # By date, soonest first.
    no_date: tuple[Task, ...]  # By school.
    passed: tuple[Task, ...]  # By date, oldest first.
    # Schools we have no requirements for: their list is incomplete, not empty.
    requirements_unknown: tuple[str, ...]


def build_checklist(
    schools: Iterable[PlannedSchool], academic_year: str, now: datetime
) -> Checklist:
    """The checklist of a plan for an admission cycle, as of `now`, which needs a time zone."""
    if now.utcoffset() is None:
        raise ValueError("now needs a time zone: the day depends on where the school is")

    # The ids settle two schools with the same name, whatever order they came in.
    ordered = sorted(schools, key=lambda s: (s.name.casefold(), s.id))
    tasks = [t for s in ordered for t in _school_tasks(s, academic_year, now)]
    dated = sorted(
        ((t.due.on, t.due.days_left, t) for t in tasks if t.due.on and t.due.days_left is not None),
        key=lambda d: d[0],
    )
    return Checklist(
        academic_year=academic_year,
        this_week=tuple(t for _, left, t in dated if 0 <= left < WEEK.days),
        later=tuple(t for _, left, t in dated if left >= WEEK.days),
        no_date=tuple(t for t in tasks if t.due.on is None),
        passed=tuple(t for _, left, t in dated if left < 0),
        requirements_unknown=tuple(
            s.id for s in ordered if not _requirements(s.requirements, academic_year)
        ),
    )


def _school_tasks(school: PlannedSchool, academic_year: str, now: datetime) -> list[Task]:
    rounds = [school.round] if school.round else _rounds(school.deadlines, academic_year)
    dues = {r: _due(school.deadlines, r, academic_year, now) for r in rounds}
    # One task for each round, even a passed one, or one without a date.
    applications: list[tuple[Round | None, Due]] = [*dues.items()] or [(None, _without_date())]

    # A passed round is no longer a choice. A round without a date may still be open.
    still_open = [
        (r, due) for r, due in applications if due.days_left is None or due.days_left >= 0
    ]

    if len(applications) == 1:
        ((needed_round, needed_by),) = applications
    elif len(still_open) == 1:
        ((needed_round, needed_by),) = still_open
    else:
        needed_round, needed_by = None, _without_date(NoDate.ROUND_NOT_CHOSEN)

    return [
        *(
            Task(
                id=_task_id(
                    school, academic_year, "application", *((r.name, str(r.number)) if r else ())
                ),
                school_id=school.id,
                school_name=school.name,
                kind=TaskKind.APPLICATION,
                name=None,
                language=None,
                round=r,
                minimum_score=None,
                confirmed=True,
                from_earlier_cycle=False,
                source=None,
                due=due,
            )
            for r, due in applications
        ),
        *(
            Task(
                id=_task_id(school, academic_year, q.requirement_type, q.name.casefold()),
                school_id=school.id,
                school_name=school.name,
                kind=TaskKind(q.requirement_type),
                name=q.name,
                language=q.language,
                round=needed_round,
                minimum_score=q.minimum_score,
                confirmed=q.status == "known",
                from_earlier_cycle=start_year(q.academic_year) < start_year(academic_year),
                source=_source(q),
                due=needed_by,
            )
            for q in _requirements(school.requirements, academic_year)
        ),
    ]


def _task_id(school: PlannedSchool, academic_year: str, *parts: str) -> str:
    """The same task keeps its id when its date, its source or the student's round changes."""
    return ":".join((school.id, str(start_year(academic_year)), *parts))


def _source(row: Requirement | Deadline) -> Source:
    return Source(url=row.source_url, academic_year=row.academic_year, fetched_at=row.fetched_at)


def _without_date(reason: NoDate = NoDate.UNKNOWN, row: Deadline | None = None) -> Due:
    return Due(
        on=None,
        time_zone=None,
        days_left=None,
        no_date=reason,
        source=_source(row) if row else None,
    )


def _rounds(deadlines: Iterable[Deadline], academic_year: str) -> list[Round]:
    """The rounds of this cycle and of the latest earlier one.

    The earlier cycle counts because schools publish their rounds one at a time: with only Early
    Decision out, the student must still see that Regular exists and has no date yet.
    """
    cycle = start_year(academic_year)
    past = [d for d in deadlines if start_year(d.academic_year) <= cycle]
    earlier = max((y for d in past if (y := start_year(d.academic_year)) < cycle), default=cycle)
    found = {d.round for d in past if start_year(d.academic_year) in (cycle, earlier)}
    return sorted(found, key=lambda r: (r.name, r.number))


def _due(deadlines: Iterable[Deadline], round: Round, academic_year: str, now: datetime) -> Due:
    """The date of a round in this cycle, never another cycle's."""
    cycle = start_year(academic_year)
    newest_first = sorted(
        (d for d in deadlines if d.round == round and start_year(d.academic_year) <= cycle),
        key=lambda d: (start_year(d.academic_year), d.fetched_at),
        reverse=True,
    )
    current = [d for d in newest_first if start_year(d.academic_year) == cycle]
    dated = [
        (d, d.due_on, zone)
        for d in current
        if d.status == "known" and d.due_on and (zone := _zone(d.time_zone))
    ]
    if dated:
        row, due_on, zone = dated[0]
        return Due(
            on=due_on,
            time_zone=zone.key,
            days_left=(due_on - now.astimezone(zone).date()).days,
            no_date=None,
            source=_source(row),
            sources_disagree=len({(on, z.key) for _, on, z in dated}) > 1,
        )
    if current:
        rolling = [d for d in current if d.status == "known" and d.round.name == "rolling"]
        if rolling:
            return _without_date(NoDate.ROLLING, rolling[0])
        return _without_date(NoDate.UNKNOWN, current[0])
    if newest_first:
        return _without_date(NoDate.EARLIER_CYCLE_ONLY, newest_first[0])
    return _without_date()


def _zone(name: str | None) -> ZoneInfo | None:
    """The time zone, or None for a name that isn't one: the catalog doesn't check it.

    Such a date counts as unknown, so one bad row can't break the whole plan.
    """
    try:
        return ZoneInfo(name) if name else None
    except (KeyError, ValueError, OSError):
        return None


def _requirements(rows: Iterable[Requirement], academic_year: str) -> list[Requirement]:
    """What the school asks of an international applicant, one row for each thing it asks.

    From the latest cycle available for each type, like `facts.of_cycle`: a document dropped this
    year doesn't come back, and tests published first don't hide last year's documents.
    """
    cycle = start_year(academic_year)
    usable = [
        q for q in rows if q.applicant_type != "domestic" and start_year(q.academic_year) <= cycle
    ]
    newest: dict[str, int] = {}
    for q in usable:
        year = start_year(q.academic_year)
        newest[q.requirement_type] = max(newest.get(q.requirement_type, year), year)

    best: dict[tuple[str, str], Requirement] = {}
    for q in usable:
        if start_year(q.academic_year) != newest[q.requirement_type]:
            continue
        key = (q.requirement_type, q.name.casefold())
        if key not in best or _preference(q) > _preference(best[key]):
            best[key] = q
    return [best[key] for key in sorted(best)]


def _preference(q: Requirement) -> tuple[bool, bool, datetime]:
    """Known first, then published for international students, then the most recently fetched."""
    return (q.status == "known", q.applicant_type == "international", q.fetched_at)
