# 2. Next.js, FastAPI, PostgreSQL with pgvector, and LiteLLM

Status: proposed
Date: 2026-12-07
Comes out of: [discussion 1 (architecture and ideas)](https://github.com/codehubbers/next-step-ai/discussions/1)

## Context

The project needs a web interface, an API that does the matching and the AI work, a store for school data and for the text used to answer questions, and access to language models that stays affordable for a free tool. The skills mentioned so far in the discussion point to TypeScript on the front end and Python on the AI side, and LiteLLM came up for model access. The team is volunteers with a few hours a week, so every extra service is something someone has to keep running.

## Decision

- **Web app:** Next.js.
- **API:** FastAPI, in Python, because the AI, data extraction and retrieval tooling is strongest there.
- **Database:** one PostgreSQL with the pgvector extension, for both the school data and the retrieval embeddings. No separate search engine or vector database until we can show we need one.
- **Model access:** a LiteLLM gateway in front of every model. A small default model with usage limits serves everyone (per session in phase 1, per user once accounts exist); bringing your own API key (BYOK) is optional.

## Consequences

- Two services and one database to run, test and deploy.
- Contributors need either TypeScript or Python, not both, to work on one side.
- pgvector may become a limit if retrieval grows large. Moving to a dedicated store would then need its own decision record.
- Changing model provider is a gateway setting, not a code change.
- No rotating between free model APIs to cut costs: it makes answers inconsistent and can break providers' terms.
