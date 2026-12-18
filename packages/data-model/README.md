# next-step-data

The shared data model of next-step-ai: schools, the facts we know about them, application requirements and deadlines, per-country rules for international students, and the passages of official pages used to explain a result. The API and the worker both import it, and its Alembic migrations create the `catalog` schema in PostgreSQL.

Why it looks the way it does is in [ADR 0007](../../docs/adr/0007-data-model.md). The short version: every value carries its source, its fetch date and its year, and a missing value is stored as unknown, never as zero ([ADR 0003](../../docs/adr/0003-provenance-and-unknown-values.md)). The database refuses a row that breaks these rules, whatever code writes it.

## Tables

| Table               | Holds                                                                                                                            |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `school`            | Name, country, region, city, coordinates, website                                                                                |
| `school_identifier` | The id each source gives a school, such as the College Scorecard unit id                                                         |
| `fact_field`        | The fields a fact can have, with their kind (amount, number, rate, text) and unit. New fields are a migration                    |
| `school_fact`       | One value per row: field, value or unknown, currency or language, applicant type, year, source, fetch date                       |
| `requirement`       | Tests, documents and minimum scores, per applicant type. One row per source                                                      |
| `deadline`          | Round, its number, date and time zone, per academic year. One row per source                                                     |
| `country_rule`      | Visa, work during and after study, scholarship eligibility and living costs, per country, with a source. One open rule per scope |
| `source_chunk`      | Passages of official pages, with their embedding and the name of the model that made it                                          |
| `ingestion_run`     | Each run of an ingestion job, including the ones that failed                                                                     |

## Run the tests

The tests check database constraints, so they need a PostgreSQL with pgvector that you can wipe:

```sh
docker run -d --name next-step-db -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:5432:5432 pgvector/pgvector:pg18
export DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5432/postgres
uv sync
uv run pytest
```

## Change the schema

1. Edit `src/next_step_data/models.py`.
2. Generate a migration and read it before committing: `uv run alembic revision --autogenerate -m "what changes" --rev-id 0004`.
3. Check that models and migrations agree, and that the migration can be undone: `uv run alembic check`, then `uv run alembic downgrade base && uv run alembic upgrade head`.

CI runs the same commands on every pull request that touches this package.
