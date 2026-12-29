"""Real yearly cost of a school for an international student: unknown is not zero (issue #13).

    yearly cost = tuition + required fees + housing + other living costs

The rules come from docs/architecture.md (Cost: unknown is not zero) and ADR 0003:

- Any missing part makes the total unknown. An unknown total is never within budget, never
  cheaper, and the parts that are missing are named so the explanation can say which.
- `tuition_and_fees`, when a source publishes them as one amount, stands for tuition and
  required fees together. It is never added to either of them, and an amount for any
  applicant never replaces tuition or fees published for international students.
- `cost_of_attendance` is the total a school publishes. It never fills in a missing part.
- Aid is shown separately. It is subtracted only when the school publishes it for
  international students. Aid for domestic students, or for all applicants without saying
  international students get it, never lowers the cost: it is named, not counted.

The module reads values shaped like `catalog.school_fact` rows, each with its source, and
does no I/O: the database access comes later, the rules can be tested now.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

ApplicantType = Literal["any", "domestic", "international"]

# The parts of the yearly cost, in the order of the formula.
PARTS = ("tuition", "required_fees", "housing", "other_living_costs")
# Published as one amount by some sources, for the first two parts.
TUITION_AND_FEES = "tuition_and_fees"


@dataclass(frozen=True)
class Fact:
    """One value about a school, as stored in `catalog.school_fact` (ADR 0003)."""

    field: str
    status: Literal["known", "unknown"]
    value: Decimal | None
    currency: str | None
    applicant_type: ApplicantType
    academic_year: str
    source_url: str
    fetched_at: datetime


@dataclass(frozen=True)
class Part:
    """A part of the cost: its amount and the fact it comes from, or nothing when unknown."""

    name: str
    fact: Fact | None

    @property
    def known(self) -> bool:
        return self.fact is not None

    @property
    def amount(self) -> Decimal | None:
        return self.fact.value if self.fact else None


class Budget(StrEnum):
    WITHIN = "within"
    OVER = "over"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class YearlyCost:
    """The yearly cost of one school for one academic year, with where each part comes from."""

    academic_year: str
    # The parts that were added, in the order of the formula. When the school publishes
    # tuition and fees as one amount, it replaces the first two.
    parts: tuple[Part, ...]
    # Total before aid, or None when any part is unknown or the parts use several currencies.
    total: Decimal | None
    currency: str | None
    # Names of the parts with no known value, for the explanation ("housing cost unknown").
    missing: tuple[str, ...]
    # The known parts use several currencies, so they can't be added: with `missing`, the
    # reason an unknown total gives in the explanation.
    currency_mismatch: bool
    # Aid the school publishes for international students: shown apart, subtracted in `net`.
    international_aid: Part
    # Aid the school publishes for other applicants (domestic students, or all applicants
    # without saying international students get it), when there is no international aid.
    # The explanation says it exists and that it isn't counted; it never lowers the cost.
    aid_not_counted: Fact | None
    # International aid is in another currency than the total, so it isn't subtracted: with
    # a known total, the reason `net` is unknown in the explanation.
    aid_currency_mismatch: bool
    # Total after international aid, or None when either is unknown. Never below zero: aid
    # larger than the cost covers it, it doesn't pay the student (the aid is shown apart).
    net: Decimal | None

    @property
    def known(self) -> bool:
        return self.total is not None


def _pick(facts: list[Fact], field: str) -> Fact | None:
    """The value of `field` for an international student, or None when it isn't known.

    A value published for international students wins over one for any applicant; a value
    for domestic students is never used. When several sources publish a known value, the
    most recently fetched one is used.

    A value stored as unknown for international students also falls back to the one for
    any applicant: "unknown" says a source didn't publish it, not that it differs, and the
    value for any applicant covers international students unless they have their own.
    """
    return _latest(facts, field, ("international",)) or _latest(facts, field, ("any",))


def yearly_cost(facts: Iterable[Fact], academic_year: str) -> YearlyCost:
    """The real yearly cost for an international student, from one school's facts."""
    # Every value here is an amount of money: one without a currency can't be added or
    # compared, so it counts as unknown. The catalog refuses such a row (ADR 0003); this keeps
    # a bad row mapping from giving a total that `cheaper` would rank.
    year = [f for f in facts if f.academic_year == academic_year and f.currency is not None]

    parts = (*_tuition_and_fees(year), *(Part(name, _pick(year, name)) for name in PARTS[2:]))

    missing = tuple(p.name for p in parts if not p.known)
    currencies = {p.fact.currency for p in parts if p.fact}
    total: Decimal | None = None
    currency: str | None = None
    # Amounts in several currencies are not added: the total stays unknown.
    if not missing and len(currencies) == 1:
        total = sum((p.amount for p in parts if p.amount is not None), Decimal(0))
        (currency,) = currencies

    aid = Part("aid", _latest(year, "aid", ("international",)))
    not_counted = None if aid.known else _latest(year, "aid", ("domestic", "any"))
    aid_currency_mismatch = (
        total is not None and aid.fact is not None and aid.fact.currency != currency
    )
    net = None
    if total is not None and aid.fact and not aid_currency_mismatch:
        net = max(total - (aid.amount or Decimal(0)), Decimal(0))

    return YearlyCost(
        academic_year=academic_year,
        parts=parts,
        total=total,
        currency=currency,
        missing=missing,
        currency_mismatch=len(currencies) > 1,
        international_aid=aid,
        aid_not_counted=not_counted,
        aid_currency_mismatch=aid_currency_mismatch,
        net=net,
    )


def _tuition_and_fees(year: list[Fact]) -> list[Part]:
    """The first two parts: tuition and required fees, or the one amount that stands for both.

    What a school publishes for international students comes first, as a pair or as one
    amount, then what it publishes for any applicant.
    """
    tuition = _pick(year, "tuition")
    fees = _pick(year, "required_fees")
    international = [f for f in (tuition, fees) if f and f.applicant_type == "international"]
    bundled = _latest(year, TUITION_AND_FEES, ("international",))
    if len(international) == 2 or (tuition and fees and not bundled):
        return [Part("tuition", tuition), Part("required_fees", fees)]
    if not bundled and not international:
        # A combined amount for any applicant can leave out what international students
        # pay: it never replaces a part published for them.
        bundled = _latest(year, TUITION_AND_FEES, ("any",))
    if bundled:
        # One amount for both: it replaces them, it is never added to either.
        return [Part(TUITION_AND_FEES, bundled)]
    return [Part("tuition", tuition), Part("required_fees", fees)]


def _latest(facts: list[Fact], field: str, applicant_types: tuple[str, ...]) -> Fact | None:
    """The most recently fetched known value of `field` for one of `applicant_types`."""
    known = [
        f
        for f in facts
        if f.field == field
        and f.applicant_type in applicant_types
        and f.status == "known"
        and f.value is not None
    ]
    return max(known, key=lambda f: f.fetched_at) if known else None


def budget_status(cost: YearlyCost, yearly_budget: Decimal | None, currency: str) -> Budget:
    """Within or over the student's budget, compared before aid, or unknown.

    Unknown when the cost or the budget is unknown, or when they are in different
    currencies: an unknown cost is never within budget.
    """
    if cost.total is None or yearly_budget is None or cost.currency != currency:
        return Budget.UNKNOWN
    return Budget.WITHIN if cost.total <= yearly_budget else Budget.OVER


def cheaper(a: YearlyCost, b: YearlyCost) -> YearlyCost | None:
    """The cheaper of two schools before aid, or None when it can't be said.

    None when either total is unknown, when they use different currencies, or when they
    cost the same: a school with a missing part is never called cheaper.
    """
    if a.total is None or b.total is None or a.currency != b.currency:
        return None
    if a.total == b.total:
        return None
    return a if a.total < b.total else b
