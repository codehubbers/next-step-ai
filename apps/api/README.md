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
  students is subtracted, and other aid is named but not counted. When the
  on-campus housing and living costs are incomplete, a complete off-campus
  pair replaces both and sets `off_campus_living`, which must be shown with
  the cost (#47); the two are never mixed. An unknown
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
- The shortlist ([`shortlist.py`](src/nextstep_api/shortlist.py), issue #43):
  a checked profile, the candidate schools' facts and an admission cycle in;
  each school's label, cost and budget status out, with the facts behind them.
  Ordered by label, then name, never by cost. Over-budget schools stay, with
  the amount they are over before aid; so do unknown-cost schools, with what's
  missing. Schools without enough data are listed apart, and target countries
  outside `countries.COVERED` are named as not covered yet. No HTTP route yet
  (#69).
- Reading the catalog ([`catalog.py`](src/nextstep_api/catalog.py), issue #69):
  the schools of the countries searched, with their facts, in one query. It
  passes on unknown values, every year and every source as they are stored;
  the rules choose between them. No route calls it yet.

The API never imports `apps/worker`: it talks to it through the database and
a queue. The shared catalog models come from `packages/data-model`
(`next_step_data`). The API only reads `catalog`; anything it stores later goes
into its own schema.

## Run it

Needs [uv](https://docs.astral.sh/uv/); it fetches Python 3.12 (`.python-version`)
if you don't have it. From `apps/api`:

```sh
uv sync --extra dev
uv run uvicorn nextstep_api.main:app --reload --no-proxy-headers
```

`--no-proxy-headers` is required, not optional: uvicorn enables `proxy_headers=True`
by default and trusts `127.0.0.1`/`::1`, which rewrites `request.client.host` from
`X-Forwarded-For` before the gateway sees it. With a local proxy or a server-side
Next.js call from the same machine, omitting the flag lets callers pick a fresh IP
per request (and defeats per-IP limits) or collapse everyone onto `127.0.0.1`.

`uv.lock` pins every dependency. After changing them in `pyproject.toml`, run
`uv lock` and commit the updated lock file; CI fails if it's out of date.

Then open http://localhost:8000/health (returns `{"status": "ok"}`) or
http://localhost:8000/docs for the interactive docs.

## Calling it from the web app

The browser calls the API directly (#29), so the API has to name the web app's
origin or the browser blocks the request. `NEXTSTEP_API_CORS_ORIGINS` is a
comma-separated list of allowed origins ([`cors.py`](src/nextstep_api/cors.py)):

- unset: `http://localhost:3000`, which is `bun run dev` in `apps/web`, so the
  two work together locally with no setup;
- deployed: the web app's real origin, e.g.
  `NEXTSTEP_API_CORS_ORIGINS=https://nextstep.example`;
- `*` is refused at startup, and an empty value allows no browser origin.

Only `GET` and `POST` with the `Content-Type` and `X-Session-Id` headers are
allowed, and no cookies (phase 1 has no accounts). A CORS error in the
browser console usually means the page's origin isn't in the list.

## Check it

```sh
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

The catalog tests need PostgreSQL 18 with pgvector, and are skipped without
`DATABASE_URL`. Point it at a database you can wipe, since they drop and
recreate the `catalog` schema:

```sh
export DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5432/next_step_test
```

CI runs the same three checks, with a database: [`.github/workflows/api.yml`](../../.github/workflows/api.yml).

## Model gateway (issue #10, ADR 0002)

`src/nextstep_api/gateway.py` is the only path to a model (`litellm.acompletion`).
Matching, comparison and checklists never call it. Endpoints that need a model
(such as shortlist explanations, #15) depend on `GatewayDep` and `CallerDep`, and
`main.py` already registers the gateway's error handlers:

```python
from nextstep_api.gateway import CallerDep, GatewayDep


@router.post("/example")
async def example(caller: CallerDep, gateway: GatewayDep) -> dict[str, str]:
    result = await gateway.complete([{"role": "user", "content": "..."}], caller)
    return {"text": result.text, "model": result.model}
```

Callers pass `X-Session-Id` (a random id the web app keeps in `sessionStorage`,
for example `crypto.randomUUID()` — never a personal detail). If the browser calls
the API directly (option A in #29), CORS must list `X-Session-Id` under
`allow_headers`. The gateway limits per session and per IP and reads only
`request.client.host`; `get_caller` never reads `X-Forwarded-For` itself. Keeping
`request.client.host` trustworthy depends on uvicorn not rewriting it: run with
`--no-proxy-headers` (above), and keep any start command (#29 deploy config,
Dockerfile) on `--no-proxy-headers` too. If #29 puts a reverse proxy in front,
start uvicorn with `--forwarded-allow-ips` set to that proxy's exact address(es)
instead — uvicorn then picks the right-most untrusted address in `X-Forwarded-For`.

All settings come from the environment (`GatewayConfig.from_env()`), and the
default model is a gateway setting, not a code change:

| Variable | Default | What it bounds |
| --- | --- | --- |
| `NEXTSTEP_LLM_MODEL` | `gpt-4o-mini` | Default small model (env-configurable until the roadmap's model question is settled) |
| `NEXTSTEP_LLM_API_KEY` | unset | Project key for the default model; unset lets LiteLLM read its usual provider env var (e.g. `OPENAI_API_KEY`) |
| `NEXTSTEP_LLM_MAX_TOKENS` | `800` | Max output tokens per call (caller requests above this are clamped down) |
| `NEXTSTEP_LLM_MAX_INPUT_TOKENS` | `32000` | Max estimated input tokens per prompt (refused with 413 before calling the model) |
| `NEXTSTEP_LLM_TIMEOUT_SECONDS` | `30` | Per-call provider timeout |
| `NEXTSTEP_LLM_WINDOW_SECONDS` | `3600` | Sliding window for request and token limits |
| `NEXTSTEP_LLM_SESSION_REQUESTS` | `30` | Requests per session per window |
| `NEXTSTEP_LLM_IP_REQUESTS` | `90` | Requests per IP per window (higher, since students share school/home IPs) |
| `NEXTSTEP_LLM_SESSION_TOKENS` | `120000` | Input + output tokens per session per window |
| `NEXTSTEP_LLM_IP_TOKENS` | `360000` | Input + output tokens per IP per window |
| `NEXTSTEP_LLM_DAILY_BUDGET_USD` | `5.0` | Daily ceiling on default-model spend across all callers (UTC days) |
| `NEXTSTEP_LLM_INPUT_COST_PER_1K_USD` | unset | Explicit input USD price per 1K tokens (required together with output override for unpriced models) |
| `NEXTSTEP_LLM_OUTPUT_COST_PER_1K_USD` | unset | Explicit output USD price per 1K tokens (required together with input override) |

Notes:

- The gateway is built at API startup (`lifespan` in `main.py`), so an invalid
  `NEXTSTEP_LLM_*` setting fails when the server boots, not on the first request.
  That includes `NEXTSTEP_LLM_MODEL` having no price in LiteLLM's price map unless
  both `*_COST_PER_1K_USD` overrides are set: otherwise the spend cap can't price
  tokens and a cheap per-token fallback would understate real spend. The overrides
  must both be positive and finite.
- `NEXTSTEP_LLM_DAILY_BUDGET_USD` is **global**, not per session or per IP. Someone
  with many IPs or IPv6 /64 prefixes can burn through the day's budget for
  everyone; per-session/per-IP limits only slow that down. That's an accepted phase 1
  backstop.
- Per-IP limits key IPv6 by `/64` (and fold IPv4-mapped IPv6 into IPv4) so rotating
  addresses inside one line's prefix doesn't reset limits. If a response omits token
  usage or reports 0 tokens, its reserved tokens and cost stay charged.
- Limits and spend counters are in memory per API process — fine for the
  single-process phase 1 service. Running multiple instances later needs a shared
  store. In phase 2, limits become per-user (`Caller.session_id` carries the user
  id); BYOK keys follow [ADR 0006](../../docs/adr/0006-bring-your-own-key.md).
- Prompts, profiles and keys are never logged. Provider error text is never
  passed back to clients (it can echo a key); clients get a generic 503, and limits
  get a 429 with `Retry-After`. LiteLLM telemetry is turned off. Failed provider
  calls refund their token/spend reservation but still count toward request limits.
