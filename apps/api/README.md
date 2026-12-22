# API

The FastAPI service (ADR 0002, ADR 0005). It will hold matching, profile
handling and answers; for now it only has a health check.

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
