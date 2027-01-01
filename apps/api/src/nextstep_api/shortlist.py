"""The shortlist: a profile and candidate schools in, labelled and costed schools out (issue #43).

Puts together the matching rules (#12) and the cost model (#13) for every candidate school. Like
them it is pure: it reads no database and calls no model, so the same input always gives the same
list (ADR 0001). The rules it adds, agreed on #43 and #12:

- Nothing is hidden because of its cost. A school over budget is listed with how much it is over,
  before aid, and a school whose cost is unknown is listed with the parts that are missing.
- The order is by label (reach, match, safety), then by name. It is not a ranking, and cost plays
  no part in it: an unknown cost has no honest place in a list sorted by cost.
- Schools without enough data are listed apart, never labelled.
- Target countries we have no data for are named, so "we don't have schools for this country yet"
  is never shown as "no school matched".

Each school keeps its `Classification` and `YearlyCost`, which hold the facts they were read from:
the explanation (#15) quotes its sources from there, without going back to the catalog.

The intended major and the grades are not used: we have no program data yet, and the phase 1 rules
don't read grades.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from nextstep_api.cost import Budget, YearlyCost, budget_status, yearly_cost
from nextstep_api.countries import COVERED
from nextstep_api.facts import Fact
from nextstep_api.matching import Classification, Label, Scores, classify
from nextstep_api.profile import Profile

# The order of the labelled groups.
LABEL_ORDER = (Label.REACH, Label.MATCH, Label.SAFETY)


@dataclass(frozen=True)
class School:
    """A candidate school and everything the catalog knows about it."""

    id: str
    name: str
    country: str  # ISO 3166-1 alpha-2, like `Profile.target_countries`.
    facts: tuple[Fact, ...]


@dataclass(frozen=True)
class ListedSchool:
    """A school as the student sees it, with the facts its label and its cost came from."""

    id: str
    name: str
    country: str
    classification: Classification
    cost: YearlyCost
    # Compared before aid. `cost.net` is the total after international aid, when it is known.
    budget: Budget
    # How much the total before aid is over the budget, in `cost.currency`; None unless over.
    over_budget_by: Decimal | None


@dataclass(frozen=True)
class Shortlist:
    academic_year: str
    # Labelled schools: reach, then match, then safety, by name inside each.
    schools: tuple[ListedSchool, ...]
    # Schools that can't be labelled, by name. `classification.reasons` says what is missing.
    not_enough_data: tuple[ListedSchool, ...]
    # The covered countries the list was built from.
    searched_countries: tuple[str, ...]
    # The student's target countries we have no data for, in the order they gave them.
    uncovered_countries: tuple[str, ...]

    @property
    def no_school_matched(self) -> bool:
        """We looked in at least one country we cover and found nothing to list.

        False when every target country is uncovered: then we didn't look, and the message is
        about our data, not about the student.
        """
        return bool(self.searched_countries) and not self.schools and not self.not_enough_data


def build_shortlist(profile: Profile, schools: Iterable[School], academic_year: str) -> Shortlist:
    """The shortlist for an admission cycle, from the candidate schools' facts.

    A student who names no target country gets the schools of every country we cover.
    """
    targets = profile.target_countries
    searched = tuple(c for c in targets if c in COVERED) if targets else tuple(sorted(COVERED))

    listed = sorted(
        (_listed(profile, s, academic_year) for s in schools if s.country in searched),
        # The id settles two schools with the same name, whatever order they came in.
        key=lambda s: (s.name.casefold(), s.id),
    )

    return Shortlist(
        academic_year=academic_year,
        schools=tuple(
            s for label in LABEL_ORDER for s in listed if s.classification.label is label
        ),
        not_enough_data=tuple(s for s in listed if s.classification.label is Label.NOT_ENOUGH_DATA),
        searched_countries=searched,
        uncovered_countries=tuple(c for c in targets if c not in COVERED),
    )


def _listed(profile: Profile, school: School, academic_year: str) -> ListedSchool:
    cost = yearly_cost(school.facts, academic_year)
    status, over_by = _against_budget(profile, cost)
    return ListedSchool(
        id=school.id,
        name=school.name,
        country=school.country,
        classification=classify(_scores(profile), school.facts, academic_year),
        cost=cost,
        budget=status,
        over_budget_by=over_by,
    )


def _scores(profile: Profile) -> Scores | None:
    tests = profile.test_scores
    if tests is None:
        return None
    return Scores(sat_total=tests.sat_total, act_composite=tests.act_composite)


def _against_budget(profile: Profile, cost: YearlyCost) -> tuple[Budget, Decimal | None]:
    if profile.budget is None:
        return Budget.UNKNOWN, None
    yearly = Decimal(profile.budget.yearly_amount)
    status = budget_status(cost, yearly, profile.budget.currency)
    if status is Budget.OVER and cost.total is not None:
        return status, cost.total - yearly
    return status, None
