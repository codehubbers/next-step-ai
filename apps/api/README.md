# API

The FastAPI service (ADR 0002, ADR 0005). It will hold matching, profile
handling and answers. So far:

- `GET /health`: liveness check.
- `POST /profile/check`: checks a student profile and sends it back cleaned, or
  a 422 naming each field that's wrong ([`profile.py`](src/nextstep_api/profile.py),
  issue #11). Grades are kept as the student gives them, with no conversion;
  test scores and budget are optional, and missing means unknown, never zero.
  Nothing is stored or logged. The schema is in `/openapi.json` as `Profile`.
- The real yearly cost of a school for an international student
  ([`cost.py`](src/nextstep_api/cost.py), issue #13): tuition, required fees,
  housing and other living costs, each with the fact it comes from. A missing
  part makes the total unknown and is named; `tuition_and_fees` replaces the
  first two parts and is never added to them; the published
  `cost_of_attendance` never fills a gap; only aid published for international
  students is subtracted, and other aid is named but not counted. An unknown
  total is never within budget and never cheaper. No HTTP route yet: matching
  (#12) will call it.
- The matching rules ([`matching.py`](src/nextstep_api/matching.py), issue
  #12): reach, match, safety or not enough data, from the admission rate and the
  student's SAT or ACT score against the school's 25th and 75th percentiles.
  Scorecard's reading and math endpoints are summed when no combined SAT range
  exists, with an explicit approximation caveat. Matching and cost both accept
  an admission cycle and select each field's latest available cohort, keeping
  the real cohort year on the source facts. A student without a score is
  matched on the rate alone and never gets Safety.

The API never imports `apps/worker`: it talks to it through the database and
a queue. It does not use the database yet. When it does, the shared catalog
models come from `packages/data-model` (`next_step_data`), and the API keeps
its own schema rather than writing into `catalog`.

## Run it

Needs [uv](https://docs.astral.sh/uv/); it fetches Python 3.12 (`.python-version`)
if you don't have it. From `apps/api`:

```sh
uv sync --extra dev
uv run uvicorn nextstep_api.main:app --reload
```

`uv.lock` pins every dependency. After changing them in `pyproject.toml`, run
`uv lock` and commit the updated lock file; CI fails if it's out of date.

Then open http://localhost:8000/health (returns `{"status": "ok"}`) or
http://localhost:8000/docs for the interactive docs.

## Check it

```sh
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

CI runs the same three checks: [`.github/workflows/api.yml`](../../.github/workflows/api.yml).
