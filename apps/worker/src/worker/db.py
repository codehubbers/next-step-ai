"""Database access for the Scorecard ingestion job.

Both the catalog data (schools, identifiers, facts) and the run log
(`ingestion_run`) live in the `next_step_data` catalog schema, so the job
imports those models and defines no tables of its own (ADR 0007). The
worker's only job is to write through them; the catalog's constraints
(provenance, unknown-never-zero, amount-needs-currency, rate-between-0-and-1,
and the run-log consistency checks) apply on every write.
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def make_session(url: str) -> sessionmaker:
    """Return a session factory for the catalog.

    The catalog schema and its tables come from the data-model migrations,
    which must be applied before the job runs: `alembic -c
    packages/data-model/alembic.ini upgrade head`. All models used here name
    their schema (`catalog`) explicitly, so the default search_path never
    creates shadow tables in `public`.
    """
    engine = create_engine(url)
    return sessionmaker(engine, expire_on_commit=False)
