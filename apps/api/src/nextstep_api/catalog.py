"""Reads candidate schools and their facts from the `catalog` schema (issue #69).

The only place where the API reads the catalog: the cost model, the matching rules and the
shortlist stay pure, and are given what this returns. It only reads. The tables belong to
`packages/data-model`, and the worker fills them (ADR 0005, ADR 0007).

Nothing is decided here. Unknown values, domestic ones and every year and source are passed on
as they are stored, because choosing between them is the rules' job (`facts.py`), and a school
without any facts is kept, so the shortlist can say there isn't enough data about it.
"""

from collections.abc import Collection

from next_step_data.models import School as SchoolRow
from next_step_data.models import SchoolFact
from sqlalchemy import Connection, and_, select

from nextstep_api.facts import Fact
from nextstep_api.shortlist import School


def load_schools(connection: Connection, countries: Collection[str]) -> list[School]:
    """The schools of these countries (ISO codes), each with all its facts.

    One query however many schools there are. It also means a school and its facts come from the
    same moment, even while the worker is importing.
    """
    rows = connection.execute(
        select(
            SchoolRow.id,
            SchoolRow.name,
            SchoolRow.country,
            SchoolFact.id.label("fact_id"),
            SchoolFact.field,
            SchoolFact.status,
            SchoolFact.value_number,
            SchoolFact.currency,
            SchoolFact.applicant_type,
            SchoolFact.academic_year,
            SchoolFact.source_url,
            SchoolFact.fetched_at,
        )
        # A `Fact` holds a number, so a text fact would look like a known value that is missing.
        .outerjoin(
            SchoolFact, and_(SchoolFact.school_id == SchoolRow.id, SchoolFact.kind != "text")
        )
        .where(SchoolRow.country.in_(countries))
        # Between two facts fetched at the same time the rules keep the first, so the order has
        # to be the same on every read (ADR 0001).
        .order_by(SchoolRow.id, SchoolFact.id)
    )

    schools: dict[int, tuple[str, str, list[Fact]]] = {}
    for row in rows:
        _, _, facts = schools.setdefault(row.id, (row.name, row.country, []))
        if row.fact_id is not None:
            facts.append(
                Fact(
                    field=row.field,
                    status=row.status,
                    value=row.value_number,
                    currency=row.currency,
                    applicant_type=row.applicant_type,
                    academic_year=row.academic_year,
                    source_url=row.source_url,
                    fetched_at=row.fetched_at,
                )
            )
    return [
        School(id=str(id), name=name, country=country, facts=tuple(facts))
        for id, (name, country, facts) in schools.items()
    ]
