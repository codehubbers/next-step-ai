"""Tests run against a real PostgreSQL with the catalog schema migrated.

The catalog's constraints (FK to fact_field, unknown-never-zero, amount-needs-
currency, rate-between-0-and-1) are the rules under test, so an in-memory
SQLite would hide them. Set DATABASE_URL to a database you can wipe:

    export DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5432/next_step_test
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from worker.scorecard import map_record

DATA_MODEL_ROOT = Path(__file__).resolve().parents[3] / "packages" / "data-model"


SAMPLE_PAYLOAD = {
    "metadata": {"total": 2, "page": 0, "per_page": 100},
    "results": [
        {
            "id": 166027,
            "school.name": "Harvard University",
            "school.city": "Cambridge",
            "school.state": "MA",
            # location.* is the nested object the API returns; school.lat/lon
            # come back empty for every school, so the old fixture hid the bug.
            "location.lat": 42.374471,
            "location.lon": -71.118313,
            # Bare hostname, as 51 of the first 100 real schools return: the
            # catalog refuses a website without a scheme.
            "school.school_url": "www.harvard.edu",
            "latest.admissions.admission_rate.overall": 0.034,
            "latest.admissions.sat_scores.25th_percentile.critical_reading": 730,
            "latest.admissions.sat_scores.75th_percentile.critical_reading": 780,
            "latest.admissions.sat_scores.25th_percentile.math": 750,
            "latest.admissions.sat_scores.75th_percentile.math": 800,
            "latest.admissions.act_scores.25th_percentile.cumulative": 34,
            "latest.admissions.act_scores.75th_percentile.cumulative": 36,
            "latest.cost.tuition.out_of_state": 57261,
            "latest.cost.tuition.in_state": 57261,
            "latest.cost.attendance.academic_year": 86393,
            # Living costs (issue #45): real Harvard values checked in the API.
            "latest.cost.roomboard.oncampus": 22130,
            "latest.cost.booksupply": 1000,
            "latest.cost.otherexpense.oncampus": 5427,
            # Off-campus figures go to separate *_off_campus fields (#47), never `housing`.
            "latest.cost.roomboard.offcampus": 18000,
            "latest.cost.otherexpense.offcampus": 6000,
            "latest.student.size": 9655,
            "latest.completion.completion_rate_4yr_150nt": 0.98,
            # Net price fields are present in real payloads; they must be dropped.
            "latest.cost.avg_net_price.overall": 19500,
        },
        {
            "id": 166683,
            "school.name": "Unknown Values College",
            "school.city": None,
            "school.state": "CA",
            "location.lat": None,
            "location.lon": None,
            "school.school_url": None,
            # Everything missing: unknown stays unknown, never zero (ADR 0003).
        },
    ],
}


@pytest.fixture()
def sample_records():
    return [map_record(r) for r in SAMPLE_PAYLOAD["results"]]


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set: these tests need a PostgreSQL database")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS catalog CASCADE"))
        connection.execute(text("DROP SCHEMA IF EXISTS worker CASCADE"))
    # Apply the catalog migrations (head), which create every table and seed
    # fact_field, including ingestion_run (data-model ADR 0007).
    command.upgrade(Config(str(DATA_MODEL_ROOT / "alembic.ini")), "head")
    yield engine
    engine.dispose()


@pytest.fixture()
def session(engine):
    """A session whose changes are rolled back after each test.

    The job calls session.commit() on success and failure alike. To keep tests
    isolated without that commit escaping to the real database, the session
    joins an outer transaction and commits reopen a savepoint rather than
    releasing the outer transaction (the SQLAlchemy pattern).
    """
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(connection, join_transaction_mode="create_savepoint")

        # Restart the savepoint after each commit so the job's session.commit()
        # (called on both success and failure) stays nested inside the outer
        # transaction and never reaches the real database.
        @event.listens_for(session, "after_transaction_end")
        def _restart_savepoint(session, _transaction):
            session.begin_nested()

        session.begin_nested()
        yield session
        session.close()
        transaction.rollback()


@pytest.fixture()
def now():
    import datetime as dt

    return dt.datetime(2026, 12, 17, tzinfo=dt.UTC)
