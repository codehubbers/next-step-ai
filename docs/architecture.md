# Architecture

Everything here is a proposal for phase 1 and is open to change through [Discussions](https://github.com/codehubbers/next-step-ai/discussions). The stack itself is recorded in [ADR 0002](adr/0002-stack.md).

## Overview

```mermaid
flowchart LR
  UI["Web app<br/>Next.js"] --> API["API + matching<br/>FastAPI (Python)"]
  API --> DB[("PostgreSQL + pgvector<br/>schools, facts, sources")]
  API --> GW["LLM gateway<br/>LiteLLM"]
  GW --> M1["Default small model<br/>(rate-limited)"]
  GW --> M2["User's own key<br/>(BYOK)"]
  ING["Ingestion jobs"] --> DB
  SRC["College Scorecard<br/>Common Data Set<br/>UK open data"] --> ING
```

Two services and one database:

- **Web app (Next.js):** the conversation, the shortlist, the comparison and the checklist.
- **API (FastAPI):** matching, the AI features and access to the data. Python because the AI and data tooling lives there.
- **PostgreSQL with pgvector:** school data, where each value came from, and the text chunks used to answer questions. No separate search engine until we can show we need one.
- **Ingestion jobs:** fetch each source on a schedule and record provenance (see [data sources](data-sources.md)).
- **LLM gateway (LiteLLM):** one interface in front of every model, with per-user limits and cost guardrails.

## Matching: data first, AI second

The shortlist is computed from data with rules anyone can read ([ADR 0001](adr/0001-data-first-matching.md)). The AI never ranks schools and never states a number that isn't in our data.

**What the AI does:**

- turns the student's free text into a structured profile, which the student checks and corrects before anything is computed;
- explains the shortlist in plain words, quoting the numbers and rules that put each school there;
- answers questions from our data with links (retrieval-augmented generation), and says "I don't know" when retrieval finds nothing.

**The first rules** (a starting point to tune in phase 1, not a final answer):

| Label           | Rule                                                                                            |
| --------------- | ----------------------------------------------------------------------------------------------- |
| Reach           | Admission rate under 20%, or the student's test score below the school's 25th percentile        |
| Safety          | Admission rate of 50% or more, and the student's score at or above the school's 75th percentile |
| Match           | Everything else with enough data                                                                |
| Not enough data | Admission rate or score ranges missing: the school is listed apart, never labeled               |

Admission rates in public data cover all applicants. Rates for international applicants are usually lower and rarely published, so every label says so.

## Cost: unknown is not zero

A student's budget is usually the first filter, so the real yearly cost is part of the first version:

```
yearly cost = tuition + required fees + housing + other living costs
```

Aid is shown separately and is never subtracted unless the school publishes aid for international students.

If any part of the cost is missing, the total is **unknown**. An unknown total is never "within budget", never "cheaper" and never left out of the explanation ([ADR 0003](adr/0003-provenance-and-unknown-values.md)).

**First test case** (suggested by @amit-timalsina in [discussion 1](https://github.com/codehubbers/next-step-ai/discussions/1)). It runs against both the shortlist and its explanation, before any real data is imported:

|              | School A | School B |
| ------------ | -------- | -------- |
| Tuition      | $18,000  | $16,000  |
| Living costs | missing  | $5,000   |
| Aid          | missing  | missing  |

With a $20,000 yearly budget, school B shows $21,000 before aid and is over budget. School A shows "housing cost unknown". The test fails if A gets a "within budget" badge, or if the explanation calls A the cheaper school.

## AI cost and models

- **Default model:** a small model behind LiteLLM, with per-user rate limits, so the free experience doesn't need an API key. Most high-school students won't have one.
- **Bring your own key (BYOK), optional:** a student or a school can plug in their own key for a larger model or higher limits. Keys stay in the browser or are encrypted at rest, and never appear in logs.
- **Most requests don't need a model at all:** matching, comparison and checklists are data and rules. Only the profile conversation, the explanations and the questions call the gateway.
- **No rotating between free APIs:** answers become inconsistent and it can break providers' terms.

## Data model (first sketch)

| Table          | Holds                                                                                                                                                                                   |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `school`       | Name, country, city, official website, identifiers in each source (for example the Scorecard unit id)                                                                                   |
| `school_fact`  | One value per row: the field (admission rate, tuition, SAT 25th percentile…), the value, its unit and currency, the academic year it applies to, the source URL and when it was fetched |
| `requirement`  | Tests, documents and minimum scores, per school and per applicant type (domestic or international)                                                                                      |
| `deadline`     | Round (early, regular, rolling), date, time zone, academic year, source                                                                                                                 |
| `source_chunk` | Text from official pages and documents, with its embedding, for answering questions                                                                                                     |

Keeping facts as rows instead of columns lets every single number carry its own source, date and year, and lets a value be missing without being zero. Every text a student reads has a language field, and every amount a currency, so translation and other currencies don't need a new schema later.

## Personal data

- **No account in phase 1:** the profile lives in the browser session. Accounts arrive in phase 2, for saving checklists.
- **No documents stored:** no transcripts, test reports or passport scans.
- **Nothing personal in logs or analytics.** Model prompts are not logged with the student's profile.
- **Minors:** an account for a user under the age of digital consent in their country needs the consent flow that country requires. To be designed in phase 2, before accounts ship.
