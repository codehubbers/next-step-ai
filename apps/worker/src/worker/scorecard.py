"""College Scorecard API client and field mapping.

Official U.S. Department of Education dataset, the first source we ingest
(docs/data-sources.md). It is reached through api.data.gov, the documented
gateway, with a free api.data.gov key sent in the `X-Api-Key` header — never
in the URL, so a request error can't leak the key into the audit table.

Important limit from docs/data-sources.md: Scorecard's *net price* figures
are computed for students receiving federal aid, which international
students cannot get. Net price fields are therefore NEVER ingested; the
exclusion is explicit below and covered by tests.

Scorecard's `latest` view mixes cohort years (admissions, cost and completion
cohorts differ), so each mapped field carries the academic year its value
really applies to, taken from the data dictionary's "Most recent" cohort
map. A single run no longer stamps every value with one wrong year.

Living costs (issues #45 and #47): `housing` is on-campus room and board
(`latest.cost.roomboard.oncampus`); `other_living_costs` is the sum of
`latest.cost.booksupply` and `latest.cost.otherexpense.oncampus`. Both are
stored as `any` in academic year `2025-26` (data dictionary: IPEDS
Institutional Characteristics, not residency- or Title IV-priced).

Off-campus estimates (#47) are stored in separate catalog fields, never
substituted into an on-campus field here: `housing_off_campus` is
`latest.cost.roomboard.offcampus`, and `other_living_costs_off_campus` is
`latest.cost.booksupply` + `latest.cost.otherexpense.offcampus`. Each sum is
written only when both of its addends are present — never a partial sum.
The cost model decides when to use the complete off-campus pair, labelled.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

#: The documented gateway. The old `api.collegescorecard.ed.gov` host does not
#: resolve (NXDOMAIN); api.data.gov fronts the same v1 schools endpoint.
API_BASE = "https://api.data.gov/ed/collegescorecard/v1"
DATA_PAGE_URL = "https://collegescorecard.ed.gov/data/"
SOURCE_NAME = "scorecard"

#: Applicant type values defined by catalog.school_fact (ADR 0007).
ANY = "any"
DOMESTIC = "domestic"
INTERNATIONAL = "international"

# Components of `other_living_costs` (books + on-campus other expenses) and
# their off-campus counterparts (#47).
BOOKSUPPLY_API_FIELD = "latest.cost.booksupply"
OTHER_EXPENSE_ON_API_FIELD = "latest.cost.otherexpense.oncampus"
HOUSING_API_FIELD = "latest.cost.roomboard.oncampus"
ROOM_BOARD_OFF_API_FIELD = "latest.cost.roomboard.offcampus"
OTHER_EXPENSE_OFF_API_FIELD = "latest.cost.otherexpense.offcampus"

#: Fields we ingest, mapped to our fact schema.
#: scorecard field -> (fact field, kind, unit, academic year, applicant_type)
#:
#: The academic year is the real cohort year of the value, from the data
#: dictionary's "Most recent" cohort map, not the year the job runs in:
#:   - admission rate, SAT, ACT, size            -> fall of the latest year
#:   - cost of attendance                        -> the latest academic year
#:   - tuition (in/out of state)                 -> the next academic year
#:   - 4-year completion rate                    -> the cohort that started
#: The year is written as the fall term's start year ("2024"); the catalog
#: format also accepts "2024-25", and cost cohorts use that form below.
#:
#: applicant_type follows ADR 0007: cost of attendance covers Title IV aid
#: recipients and, for public schools, looks like an in-state figure, so it
#: is stored as `domestic` and never reaches an international student's
#: total. US public schools publish an in-state and an out-of-state amount:
#: international students pay the second, so it is `international`, and the
#: in-state amount is `domestic`. Neither is `any`. Both are tuition AND
#: required fees in one amount, so they go in `tuition_and_fees`, which
#: replaces `tuition` + `required_fees` in a total and is never added to them.
FIELD_MAP: dict[str, tuple[str, str, str | None, str, str]] = {
    "latest.admissions.admission_rate.overall": (
        "admission_rate",
        "rate",
        None,
        "2024",
        ANY,
    ),
    "latest.admissions.sat_scores.25th_percentile.critical_reading": (
        "sat_reading_25th_percentile",
        "number",
        "score",
        "2024",
        ANY,
    ),
    "latest.admissions.sat_scores.75th_percentile.critical_reading": (
        "sat_reading_75th_percentile",
        "number",
        "score",
        "2024",
        ANY,
    ),
    "latest.admissions.sat_scores.25th_percentile.math": (
        "sat_math_25th_percentile",
        "number",
        "score",
        "2024",
        ANY,
    ),
    "latest.admissions.sat_scores.75th_percentile.math": (
        "sat_math_75th_percentile",
        "number",
        "score",
        "2024",
        ANY,
    ),
    "latest.admissions.act_scores.25th_percentile.cumulative": (
        "act_25th_percentile",
        "number",
        "score",
        "2024",
        ANY,
    ),
    "latest.admissions.act_scores.75th_percentile.cumulative": (
        "act_75th_percentile",
        "number",
        "score",
        "2024",
        ANY,
    ),
    "latest.cost.tuition.out_of_state": (
        "tuition_and_fees",
        "amount",
        "USD",
        "2025-26",
        INTERNATIONAL,
    ),
    "latest.cost.tuition.in_state": (
        "tuition_and_fees",
        "amount",
        "USD",
        "2025-26",
        DOMESTIC,
    ),
    "latest.cost.attendance.academic_year": (
        "cost_of_attendance",
        "amount",
        "USD",
        "2024-25",
        DOMESTIC,
    ),
    "latest.student.size": (
        "undergraduate_enrollment",
        "number",
        "students",
        "2024",
        ANY,
    ),
    "latest.completion.completion_rate_4yr_150nt": (
        "completion_rate",
        "rate",
        None,
        "2019-20",
        ANY,
    ),
    # Issue #45: housing is on-campus room and board. On-campus only — no
    # off-campus fallback — so the two living fields describe one situation.
    HOUSING_API_FIELD: (
        "housing",
        "amount",
        "USD",
        "2025-26",
        ANY,
    ),
    # The two components of `other_living_costs`: mapped together by
    # `map_record` (never one alone), listed here so `_request` fetches
    # both and `fact_spec` / `current_years_by_field` know their kind and year.
    BOOKSUPPLY_API_FIELD: (
        "other_living_costs",
        "amount",
        "USD",
        "2025-26",
        ANY,
    ),
    OTHER_EXPENSE_ON_API_FIELD: (
        "other_living_costs",
        "amount",
        "USD",
        "2025-26",
        ANY,
    ),
    # Issue #47: off-campus figures go in separate catalog fields; the cost
    # model never sees them mixed into `housing` / `other_living_costs`.
    ROOM_BOARD_OFF_API_FIELD: (
        "housing_off_campus",
        "amount",
        "USD",
        "2025-26",
        ANY,
    ),
    # Second component of `other_living_costs_off_campus`; `booksupply` is
    # shared with on-campus `other_living_costs` above. Both addends are
    # combined in `map_record`, never written one alone.
    OTHER_EXPENSE_OFF_API_FIELD: (
        "other_living_costs_off_campus",
        "amount",
        "USD",
        "2025-26",
        ANY,
    ),
}

#: Fact fields emitted only as a complete sum of two Scorecard components.
SUM_LIVING_FIELDS = ("other_living_costs", "other_living_costs_off_campus")

#: Net price fields exist in the payload but are federal-aid constructs.
#: They must never reach our data as an international student's cost.
EXCLUDED_NET_PRICE_PREFIXES = ("latest.cost.avg_net_price", "latest.cost.net_price")


@dataclass(frozen=True)
class MappedValue:
    """One ingested value, already mapped to the catalog fact schema."""

    field: str
    kind: str
    value: float
    academic_year: str
    applicant_type: str
    # Per-value provenance override (used by combined facts whose inputs are
    # two API fields); None uses the ingestion run's source URL.
    source_url: str | None = None


@dataclass(frozen=True)
class SchoolRecord:
    """One school's identity plus mapped latest-* values from the API.

    Coordinates come from `location.*`, the nested object the API returns;
    `school.lat`/`school.lon` are present in the schema but come back empty
    for every school, so the tests using the wrong names passed by accident.
    """

    unit_id: str
    name: str
    city: str | None
    state: str | None
    latitude: float | None
    longitude: float | None
    website: str | None
    values: list[MappedValue]


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _normalize_website(raw: Any) -> str | None:
    """Return a URL catalog.school's website_is_http check accepts.

    Scorecard returns bare hostnames (`www.aamu.edu/`) for many schools, and
    some addresses contain raw spaces (nine South University campuses:
    `.../west-palm-beach#location=West Palm Beach, FL`). The check refuses a
    space, which would roll back the whole import, so spaces become `%20`.
    """
    if not isinstance(raw, str):
        return None
    url = raw.strip()
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        url = "https://" + url.lstrip("/")
    return url.replace(" ", "%20")


def _living_sum_source_url(base_url: str, unit_id: str, other_expense_field: str) -> str:
    query = urlencode(
        {
            "id": unit_id,
            "fields": f"id,{BOOKSUPPLY_API_FIELD},{other_expense_field}",
        },
        safe=",",
    )
    return f"{base_url.rstrip('/')}/schools?{query}"


def other_living_costs_source_url(base_url: str, unit_id: str) -> str:
    """A provenance URL returning both components of `other_living_costs`.

    Points at this school's `booksupply` and `otherexpense.oncampus` on the
    Scorecard API (key travels in the header, so it is never in this URL),
    letting an explanation show where the sum came from (ADR 0003).
    """
    return _living_sum_source_url(base_url, unit_id, OTHER_EXPENSE_ON_API_FIELD)


def other_living_costs_off_campus_source_url(base_url: str, unit_id: str) -> str:
    """A provenance URL returning `booksupply` and `otherexpense.offcampus` (#47)."""
    return _living_sum_source_url(base_url, unit_id, OTHER_EXPENSE_OFF_API_FIELD)


def map_record(raw: dict[str, Any], base_url: str = API_BASE) -> SchoolRecord:
    """Map one API result row to a SchoolRecord.

    Missing/None values are skipped so unknown stays unknown (ADR 0003),
    never zero. Both `other_living_costs` and `other_living_costs_off_campus`
    are emitted only when both of their own Scorecard components are present,
    never as a partial sum. Net price is dropped defensively even if
    FIELD_MAP grows.
    """
    values: list[MappedValue] = []
    for api_field, (fact_field, kind, _unit, academic_year, applicant_type) in FIELD_MAP.items():
        if fact_field in SUM_LIVING_FIELDS:
            continue  # composite field: handled below from both components together
        v = raw.get(api_field)
        if _is_number(v):
            values.append(
                MappedValue(
                    field=fact_field,
                    kind=kind,
                    value=float(v),
                    academic_year=academic_year,
                    applicant_type=applicant_type,
                )
            )
    books = raw.get(BOOKSUPPLY_API_FIELD)
    for other_exp_field, url_fn in (
        (OTHER_EXPENSE_ON_API_FIELD, other_living_costs_source_url),
        (OTHER_EXPENSE_OFF_API_FIELD, other_living_costs_off_campus_source_url),
    ):
        other_expense = raw.get(other_exp_field)
        if _is_number(books) and _is_number(other_expense):
            books_spec = FIELD_MAP[BOOKSUPPLY_API_FIELD]
            other_spec = FIELD_MAP[other_exp_field]
            if books_spec[3] == other_spec[3] and books_spec[4] == other_spec[4]:
                values.append(
                    MappedValue(
                        field=other_spec[0],
                        kind=other_spec[1],
                        value=float(books) + float(other_expense),
                        academic_year=other_spec[3],
                        applicant_type=other_spec[4],
                        source_url=url_fn(base_url, str(raw["id"])),
                    )
                )
    # Belt and braces: even if FIELD_MAP is extended wrongly later, net price
    # can never become a fact.
    values = [v for v in values if "net_price" not in v.field and "avg_net_price" not in v.field]
    return SchoolRecord(
        unit_id=str(raw["id"]),
        name=raw.get("school.name") or "Unknown",
        city=raw.get("school.city"),
        state=raw.get("school.state"),
        latitude=raw.get("location.lat") if _is_number(raw.get("location.lat")) else None,
        longitude=raw.get("location.lon") if _is_number(raw.get("location.lon")) else None,
        website=_normalize_website(raw.get("school.school_url")),
        values=values,
    )


class ScorecardClient:
    """Paginated reader over the Scorecard schools endpoint.

    The API key travels in the `X-Api-Key` header, never as a query
    parameter: `repr(exc)` of an HTTP error contains the request URL, and a
    key in the URL would land in `ingestion_run.error`. With the header, the
    URL stored for provenance and audit carries no secret.
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = API_BASE,
        http: httpx.Client | None = None,
        per_page: int = 100,
    ):
        self.api_key = api_key or os.environ.get("DATA_GOV_API_KEY", "DEMO_KEY")
        self.base_url = base_url.rstrip("/")
        self.http = http or httpx.Client(timeout=60.0)
        self.per_page = per_page

    def api_url(self) -> str:
        """Provenance URL recorded on every fact (no key, by design)."""
        return f"{self.base_url}/schools"

    def _request(self, page: int) -> dict[str, Any]:
        fields = [
            "id",
            "school.name",
            "school.city",
            "school.state",
            "location.lat",
            "location.lon",
            "school.school_url",
            *FIELD_MAP.keys(),
        ]
        resp = self.http.get(
            f"{self.base_url}/schools",
            params={
                "fields": ",".join(fields),
                "per_page": self.per_page,
                "page": page,
                "school.operating": 1,
                # predominant=3 is "primarily bachelor's-degree granting";
                # 2 is associate's-degree community colleges, which we are not
                # importing in this first pass (see docs/data-sources.md).
                "school.degrees_awarded.predominant": 3,
            },
            headers={"X-Api-Key": self.api_key},
        )
        resp.raise_for_status()
        return resp.json()

    def iter_schools(self) -> Iterator[SchoolRecord]:
        """Yield every operating, predominantly bachelor's-degree school."""
        page = 0
        while True:
            payload = self._request(page)
            results: Iterable[dict[str, Any]] = payload.get("results", [])
            results = list(results)
            for raw in results:
                yield map_record(raw, base_url=self.base_url)
            total = payload.get("metadata", {}).get("total", 0)
            page += 1
            if not results or page * self.per_page >= total:
                return


def fact_spec(fact_field: str) -> tuple[str, str | None, str, str]:
    """(kind, unit, academic_year, applicant_type) for a mapped fact field.

    unit is None when the field's catalog fact_field row already carries it
    (the catalog's fact_field table is the source of truth for units).
    """
    for _api_field, (name, kind, unit, academic_year, applicant_type) in FIELD_MAP.items():
        if name == fact_field:
            return kind, unit, academic_year, applicant_type
    raise KeyError(fact_field)
