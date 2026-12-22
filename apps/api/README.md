# API

The FastAPI service (ADR 0002, ADR 0005). It will hold matching, profile
handling and answers. So far:

- `GET /health`: liveness check.
- `POST /profile/check`: checks a student profile and sends it back cleaned, or
  a 422 naming each field that's wrong ([`profile.py`](src/nextstep_api/profile.py),
  issue #11). Grades are kept as the student gives them, with no conversion;
  test scores and budget are optional, and missing means unknown, never zero.
  Nothing is stored or logged. The schema is in `/openapi.json` as `Profile`.

The API never imports `apps/worker`: it talks to it through the database and
a queue. It does not use the database yet. When it does, the shared catalog
models come from `packages/data-model` (`next_step_data`), and the API keeps
its own schema rather than writing into `catalog`.

## Run it

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/). From `apps/api`:

```sh
uv venv --python 3.12
uv pip install -e ".[dev]"
uv run uvicorn nextstep_api.main:app --reload
```

Then open http://localhost:8000/health (returns `{"status": "ok"}`) or
http://localhost:8000/docs for the interactive docs.

## Check it

```sh
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

CI runs the same three checks: [`.github/workflows/api.yml`](../../.github/workflows/api.yml).
