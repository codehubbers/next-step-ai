"""The catalog tests run against a real PostgreSQL with the catalog migrations applied.

They are skipped without DATABASE_URL. Set it to a database you can wipe, for example:
postgresql+psycopg://postgres:postgres@127.0.0.1:5432/next_step_test
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

ALEMBIC_INI = Path(__file__).resolve().parents[3] / "packages" / "data-model" / "alembic.ini"


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set: these tests need a PostgreSQL database")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS catalog CASCADE"))
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """A connection whose changes are rolled back after each test."""
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()
