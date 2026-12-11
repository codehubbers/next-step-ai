# 7. The data model is one Python package, and the database enforces provenance

Status: proposed
Date: 2026-12-10
Comes out of: [discussion 1 (architecture and ideas)](https://github.com/codehubbers/next-step-ai/discussions/1), [ADR 0003](0003-provenance-and-unknown-values.md) and [ADR 0005](0005-monorepo-layout.md)

## Context

ADR 0005 puts the data model in `packages/`, shared by the API and the worker. ADR 0003 says every value keeps its source, fetch date and year, and that a missing value is unknown, never zero. Several people will write to these tables: the College Scorecard ingestion, later imports, contributors entering values by hand, and one-off fixes. A rule that lives only in one ingestion job's code is a rule the next job can forget.

The discussion also asked for data the first sketch didn't have a place for: how each country treats international students (visa, work rights while studying, work after graduation, scholarship eligibility) and what living there costs (rent, commute). These change what a school really costs and whether a student can go at all.

## Decision

- **One Python package, `packages/data-model`** (`next_step_data`), with SQLAlchemy models and Alembic migrations. The API and the worker are both Python, so they import the same models. The web app reads data through the API, so no TypeScript types are generated until something needs them.
- **One PostgreSQL schema, `catalog`**, owned by this package, with its own Alembic version table. Other apps get their own schemas, as ADR 0005 says.
- **The rules of ADR 0003 are database constraints**, not only application checks:
  - `source_url`, `fetched_at` and the academic year are required on every fact, requirement and deadline, and `source_url` must be a web address;
  - a value is `known`, with exactly one value, or `unknown`, with none, so an unknown can't be stored as `0`;
  - a known amount needs an ISO 4217 currency, a known text needs a language, and a rate stays between 0 and 1.
- **Fields are declared, not free text.** `fact_field` lists the fields a fact can have and their kind (amount, number, rate, text). A new field is a migration, reviewed like code. A fact copies its field's kind, and a foreign key on the pair keeps the two in step.
- **Applicant type on facts.** Aid or tuition published for domestic students only is stored apart from the value for international students, so it can't lower an international student's cost (the second test case in the architecture).
- **Re-ingestion updates in place.** `school_fact` keeps one row per field, academic year, applicant type, school and source. Fetching a source again updates that row (`INSERT … ON CONFLICT … DO UPDATE`): `fetched_at` moves and the old value is gone. We keep the current value per source, not its history, and every ingestion job can rely on running twice without creating duplicates.
- **`country_rule`** holds per-country rules and living costs: the topic, the nationalities it applies to (all international students by default), a one or two sentence summary with its language, an optional value under the same rules as facts (hours per week, months, a monthly rent with its currency), an optional region for local costs, dates of validity, and the official source.
  - When a rule changes, we insert a new row and close the old one by setting its `valid_until`. A row's value and `valid_from` are never edited after the fact, so an explanation can still say which rule applied on a given date. The rule in force has no `valid_until`.
- **`source_chunk`** holds the passages of official pages that an explanation can quote, with the page, the position of the passage in it, its language and its embedding. pgvector is enabled by the first migration, as [ADR 0002](0002-stack.md) says.
  - The embedding model isn't chosen yet, so the column is `vector` without a fixed size, and each row names the model that produced its vector. pgvector only indexes vectors of one size: once a model is chosen, a migration adds a partial index for it (`USING hnsw ((embedding::vector(N)) vector_cosine_ops) WHERE embedding_model = '…'`). Switching models later means filling the new vectors next to the old ones, then dropping the old index, without changing the table.
  - The database computes a SHA-256 of each passage, so the worker re-embeds a passage only when its text changed.
- **A rule shared by several tables is written once** in the models, as a column factory or a mixin, and keeps the same constraint name in every table.

## Consequences

- A bug in an ingestion job fails loudly on insert instead of storing a value without a source, or a zero for a missing value.
- Constraint names are stable (`ck_school_fact_unknown_has_no_value`…), so a failed insert says which rule it broke, and the tests check each rule by name.
- Adding a field or a topic takes a migration. That is slower than writing a new string, and it is the point: someone decides what the field means before data arrives.
- The tests need a real PostgreSQL with pgvector. CI starts one; locally it is one `docker run`.
- Creating the `vector` extension needs a role allowed to do it. Where the app's role can't, an administrator runs `CREATE EXTENSION vector` once before the first migration.
- Matching, the cost total and the first test case from the architecture come in the next pull request, on top of these tables.
