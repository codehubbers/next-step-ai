# Worker

Ingestion jobs and the AI pipeline (ADR 0005). Deployed and scaled
independently of the API; the API never imports it.

## College Scorecard ingestion

First data source ([issue #9](https://github.com/codehubbers/next-step-ai/issues/9)).
Fetches the U.S. Department of Education's College Scorecard through its
official v1 endpoint on [api.data.gov](https://collegescorecard.ed.gov/data/api-documentation/)
with a free api.data.gov key, and stores one value per row with full
provenance (ADR 0003): source URL, fetch date and academic year.

Ingested fields: admission rate, SAT (critical reading and math) and ACT
percentile ranges, tuition and required fees (in-state and out-of-state,
one combined amount), cost of attendance, housing (on-campus room and
board), other living costs (books and supplies plus on-campus other
expenses), off-campus housing and other living costs (in separate catalog
fields), undergraduate size, and 4-year completion rate.

### Rules enforced

- **Writes through the shared catalog schema.** Schools, identifiers, facts
  and the run log are written through `next_step_data` models (ADR 0007),
  so the catalog's constraints apply to this job too. Nothing is defined
  here; the job only writes.
- **Idempotent:** schools are matched on (source, external id) via
  `school_identifier`, and facts on (field, academic year, applicant type,
  school, source) via `school_fact`'s unique constraint. Re-running after a
  failure creates no duplicates; a failed run is audited in
  `catalog.ingestion_run` and its data rolls back.
- **No net price as international cost:** Scorecard's net price figures are
  computed for federal-aid students. They are excluded from the field map
  and dropped again defensively in the mapper; tests cover both.
- **Cost applicant types:** cost of attendance covers Title IV aid recipients
  (and looks like an in-state figure for public schools) and is stored as
  `applicant_type = 'domestic'`. For tuition and required fees, out-of-state
  is the `international` price and in-state is `domestic` (ADR 0007);
  neither is `any`. Both go in `tuition_and_fees`, the combined amount,
  which replaces `tuition` + `required_fees` in a total and is never added
  to them.
- **Living costs (issues #45 and #47):** `housing` is `latest.cost.roomboard.oncampus`
  and `other_living_costs` is `latest.cost.booksupply` +
  `latest.cost.otherexpense.oncampus`. Both are stored as `applicant_type`
  `any` in academic year `2025-26` (IPEDS Institutional Characteristics,
  per the Scorecard data dictionary — not residency- or Title IV-priced).
  Off-campus estimates go into separate fields — `housing_off_campus`
  (`latest.cost.roomboard.offcampus`) and `other_living_costs_off_campus`
  (`latest.cost.booksupply` + `latest.cost.otherexpense.offcampus`) — and
  never fill a missing on-campus part in the worker. Every `other_living_costs*`
  sum is written only when both of its addends are present — never a
  partial sum — and carries a provenance URL returning both Scorecard
  component fields for that school so the sum can be traced back to its
  inputs (ADR 0003). Using the off-campus pair is the cost model's decision,
  always labelled as off-campus (#47).
- **Unknown is never zero:** missing API values produce no fact row. A value
  that disappears from the source for the year FIELD_MAP currently maps is
  written back as `unknown` on its existing row. Rows from an earlier year
  are history and are left alone when the years in FIELD_MAP move forward.
- **Each value keeps its real cohort year:** Scorecard's `latest` view mixes
  cohorts (admissions and size are fall of the latest year, cost of
  attendance is the latest academic year, tuition and fees the next,
  completion the year its cohort started). Each field in `FIELD_MAP` carries
  the year its value really applies to.
- **Staleness is derived, not stored:** a value is stale when its academic
  year is older than one admission cycle (`is_stale`). No column is written:
  the flag would only move when the job runs, so it would be wrong every
  August until the next import. The API can derive it from the academic year
  on the row when it reads.
- **The API key never reaches the database:** the key travels in the
  `X-Api-Key` header, never as a URL query parameter, and a failed run's
  error message is scrubbed of any `api_key=` token before it is audited.

### Running

With [uv](https://docs.astral.sh/uv/), from `apps/worker`:

```sh
uv sync --extra dev                        # installs the data-model package too
export DATA_GOV_API_KEY=...                # free key from https://api.data.gov/signup/
export DATABASE_URL=postgresql+psycopg://user:pass@host/db
# Apply the catalog migrations (creates catalog.* and seeds fact_field):
uv run alembic -c ../../packages/data-model/alembic.ini upgrade head
uv run nextstep-ingest-scorecard
```

Plain `pip install -e .` doesn't work here: pip ignores `[tool.uv.sources]`
and looks for `next-step-data` on PyPI, where it isn't published.

Tests: `uv run pytest` against a PostgreSQL with pgvector (the catalog
constraints are the rules under test). See `packages/data-model/README.md`
for a one-line `docker run` to start one.
