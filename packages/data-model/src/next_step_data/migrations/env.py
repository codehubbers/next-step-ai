"""Alembic environment for the catalog schema. The database comes from DATABASE_URL."""

import os

from alembic import context
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine, text

from next_step_data.models import SCHEMA, Base


def database_url() -> str:
    url = context.config.get_main_option("sqlalchemy.url") or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL, for example postgresql+psycopg://user@host/db")
    return url


def render_item(type_, obj, autogen_context):
    """Write pgvector's type with its import; Alembic would leave the module unimported."""
    if type_ == "type" and isinstance(obj, Vector):
        autogen_context.imports.add("from pgvector.sqlalchemy import Vector")
        return f"Vector({obj.dim or ''})"
    return False


def run_migrations_online() -> None:
    engine = create_engine(database_url())
    with engine.begin() as connection:
        # The version table lives in the schema it describes, so each app keeps its own history.
        connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            version_table_schema=SCHEMA,
            include_schemas=True,
            include_name=lambda name, type_, _: type_ != "schema" or name == SCHEMA,
            compare_type=True,
            render_item=render_item,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("Offline mode isn't supported: run the migrations against a database.")
run_migrations_online()
