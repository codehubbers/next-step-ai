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
  - `requirement` and `deadline` follow the same rule, each with its own unique key. A deadline's date isn't in its key: when a school moves a date, the row is updated. `round_number` tells apart two rounds of the same kind, such as Early Decision I and II.
- **`country_rule`** holds per-country rules and living costs: the topic, the nationalities it applies to (all international students by default), a one or two sentence summary with its language, an optional value under the same rules as facts (hours per week, months, a monthly rent with its currency), an optional region for local costs, dates of validity, and the official source.
  - `item` says what the rule is about when a topic has several: rent and commute are two `living_cost` rules for the same city. A living cost must name its item.
  - When a rule changes, we insert a new row and close the old one by setting its `valid_until`. A row's value and `valid_from` are never edited after the fact, so an explanation can still say which rule applied on a given date. The rule in force has no `valid_until`.
  - A partial unique index allows only one open rule per country, topic, item, region and list of nationalities, so inserting the new row before closing the old one fails. Nationalities are stored sorted and without repeats, so the same list is always the same scope. `valid_from` is required: when the source doesn't say since when a rule applies, it is the day we first read it.
  - The index doesn't compare closed rules with each other. Two closed periods that overlap would need an exclusion constraint and the `btree_gist` extension, which we leave out until real data shows the need.
- **`source_chunk`** holds the passages of official pages that an explanation can quote, with the page, the position of the passage in it, its language and its embedding. pgvector is enabled by the first migration, as [ADR 0002](0002-stack.md) says.
  - The embedding model isn't chosen yet, so the column is `vector` without a fixed size, and each row names the model that produced its vector. pgvector only indexes vectors of one size: once a model is chosen, a migration adds a partial index for it (`USING hnsw ((embedding::vector(N)) vector_cosine_ops) WHERE embedding_model = '…'`). Switching models later means filling the new vectors next to the old ones, then dropping the old index, without changing the table.
  - The database computes a SHA-256 of each passage, so the worker re-embeds a passage only when its text changed.
- **A combined amount has its own field.** College Scorecard publishes tuition and required fees as one number. It goes into `tuition_and_fees`, which replaces `tuition` and `required_fees` in a total and is never added to them. Storing it as `tuition` would leave the fees looking unknown, or count them twice.
- **Out-of-state is the international price.** US public schools publish an in-state and an out-of-state amount. International students pay the second, so it is stored with the applicant type `international`, and the in-state amount with `domestic`. Neither is `any`, since neither applies to everyone. A domestic student from another state has no amount of their own: that is a limit we accept, as they aren't who we build for.
- **An off-campus estimate has its own field.** College Scorecard publishes room and board and other expenses on campus and off campus. `housing` and `other_living_costs` hold the on-campus figures; `housing_off_campus` and `other_living_costs_off_campus` hold the off-campus ones, for schools without complete on-campus figures (#47). The field name is the marker, so no column on `school_fact` has to say which it is. A total uses the off-campus pair only when it is complete and the on-campus pair is incomplete. It then replaces both on-campus parts, so the two are never mixed, and the total is always shown as based on off-campus estimates.
- **The academic year is the one the value describes**, not the year it was published or fetched. A completion rate carries the year its cohort started, about six years before the data comes out for a four-year degree.
- **`ingestion_run`** logs each run of an ingestion job, including the ones that fail. It lives here and not in a schema of the worker's own because it explains the catalog's data. Its `error` must never contain an API key, so a job sends its key in a header and not in the URL.
- **A rule shared by several tables is written once** in the models, as a column factory or a mixin, and keeps the same constraint name in every table.

## Consequences

- A bug in an ingestion job fails loudly on insert instead of storing a value without a source, or a zero for a missing value.
- Constraint names are stable (`ck_school_fact_unknown_has_no_value`…), so a failed insert says which rule it broke, and the tests check each rule by name.
- Adding a field or a topic takes a migration. That is slower than writing a new string, and it is the point: someone decides what the field means before data arrives.
- The tests need a real PostgreSQL with pgvector. CI starts one; locally it is one `docker run`. PostgreSQL 18 is the minimum, for `array_sort`, which keeps the nationalities in one order.
- Creating the `vector` extension needs a role allowed to do it. Where the app's role can't, an administrator runs `CREATE EXTENSION vector` once before the first migration.
- Matching, the cost total and the first test case from the architecture come in the next pull request, on top of these tables.
