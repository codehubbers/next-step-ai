# 6. Bring your own key: what it covers, where it lives, and what happens when it fails

Status: proposed
Date: 2026-12-09
Comes out of: [discussion 1 (architecture and ideas)](https://github.com/codehubbers/next-step-ai/discussions/1) and the review of the phase 0 docs ([#2](https://github.com/codehubbers/next-step-ai/pull/2))

## Context

[ADR 0002](0002-stack.md) puts every model call behind a LiteLLM gateway, with a small default model and usage limits, and makes bringing your own API key (BYOK) optional. The [architecture](../architecture.md#ai-cost-and-models) already sets the main lines: one path for every call, the key never logged, stored encrypted only if the user saves it, limits raised but not removed. It left three questions for this record: which calls a user's key covers, how a saved key is stored, and what happens when the key fails in the middle of a conversation.

BYOK arrives in phase 2, with accounts. The people using it are mostly students who already pay for a model and want a larger one or more questions per day. Their key is a secret that can cost them money, and the conversation it pays for contains a minor's grades, budget and plans.

## Decision

**What a key covers.** A user's key pays for the calls made for that user's own conversation: the profile conversation, the explanations of their shortlist, the answers to their questions, and the keyword pass of [ADR 0004](0004-fit-is-filters-and-labels.md) once it exists. It never pays for shared work: ingestion, extraction from source documents, and the embeddings of our source chunks stay on the project's account. Query embeddings for retrieval also stay on the project's embedding model, because a query must be embedded with the same model as the index it searches.

**Which models.** The user picks a provider and a model from a list the project maintains, limited to models we have run against our prompts and safety rules. Any provider LiteLLM supports can be added to the list through a pull request. A free-text model name is not accepted.

**Checking the key.** When a key is entered, the API makes one minimal call to the provider to check it, and tells the user whether it works before anything is saved.

**Where the key lives.**

- Without an account, or without choosing to save it: the key stays in the page's memory and travels with each request over HTTPS. It is not written to local storage or cookies, so closing the tab forgets it.
- Saved to an account: the key is encrypted with a key of its own, which is itself encrypted by a master key held outside the database (in the host's secret store). Only the API decrypts it, at the moment of a call. It is never sent back to the browser; the settings page shows the provider and the last four characters. Deleting it removes the row, and deleting the account deletes it too.
- In every case, the key and the provider's raw error messages (which can echo part of a key) are kept out of logs, traces and analytics. The gateway's logging is configured to redact them, and a test checks it.

**Limits.** A user's key raises the limits but doesn't remove them: a per-user rate limit still protects the API, answer length and the safety rules are the same, and the student sees which model answered.

**When the key fails mid-conversation.** We stop and tell the user. The last complete answer stays on screen, the message says what happened (key refused, quota used up, provider not responding), and the user gets an explicit "Try with the default model" action. There is no silent fallback: the user chose their provider, and moving their conversation to another one, or onto the project's budget, without asking would surprise them. The fallback, when chosen, counts against the default model's usage limits like any other call.

This gives an acceptance case for the flow: a refused attempt leaves the previous answer intact and makes zero calls on the project's key; choosing the default model and confirming the same turn twice makes one call on the project's key and one budget reservation.

**Out of scope.** A school sharing one key across its students needs organisation accounts and their own permissions. That gets its own record when we get there.

## Consequences

- The project's costs stay predictable: shared work never depends on a user's key, and a user's key never pays for anyone else.
- Students learn what BYOK means for their data: with their key, their conversation goes to the provider they chose, under that provider's terms. The settings page says so before the key is saved.
- Maintaining the model list is ongoing work. A new model is a pull request with a run against our prompts, not a setting a user can type.
- Key storage needs a master key and its rotation from the first release of accounts, and a test that no key or provider error reaches the logs.
- The "Try with the default model" flow needs idempotent budget reservations per turn, so a double click or a retry can't spend twice. This record only asks for them in that flow; whether the default model's limits in phase 2 use the same mechanism is decided in the phase-2 issue.
