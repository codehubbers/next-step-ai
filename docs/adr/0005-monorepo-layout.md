# 5. One monorepo: web, API and worker, with shared packages

Status: proposed
Date: 2026-12-08
Comes out of: [discussion 1 (architecture and ideas)](https://github.com/codehubbers/next-step-ai/discussions/1)

## Context

The product is three deployable things — a Next.js web app, a FastAPI service, and ingestion/AI jobs — plus contracts they all share (the data model, API schemas, types). They could live in separate repositories, but the team is volunteers contributing a few hours a week, and most changes touch more than one of them at once: an endpoint and its UI, a new fact type and the worker that ingests it. Separate repos would make every such change span clones, pull requests and reviews in two places, and would drift the shared contracts unless someone syncs them by hand.

The ingestion and AI work also has different runtime needs from the API: it is long-running, scales on its own schedule, and should never add latency to a student's request.

## Decision

One repository, with each part as a workspace:

- `apps/web` — the Next.js app (App Router). Deployed as its own service.
- `apps/api` — FastAPI: matching, profile handling, answers. Deployed as its own service.
- `apps/worker` — ingestion jobs and the AI pipeline, including any agentic or LangGraph work. Deployed and scaled independently of the API, so heavy jobs never add latency to a student request. The API talks to it through the database and a queue, not by importing it.
- `packages/` — shared contracts: the data model, API schemas, and types used by both TypeScript and Python sides, generated or mirrored so the two never drift.

The runtime architecture stays as decided in [ADR 0002](0002-stack.md): two services and one database. This record decides only where the code lives. Inside the database, each app node owns its schema, keeping the boundaries explicit while staying one PostgreSQL.

Every change goes through one CI in this repository, and a single pull request can span the web app, the API and the worker when the change demands it.

## Consequences

- Contributors clone and review one repository; a feature that touches the endpoint and its UI lands in one pull request.
- The AI pipeline is isolated from the API (its own deploy, its own scaling), matching the isolation goal without needing a second repository.
- Adding a new app or shared package later (for example a CLI for ingestion) is a folder, not a new repo with its own CI and access rules.
- The trade-off: the repository mixes TypeScript and Python tooling, so CI and contributor setup must handle both from the start.