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
- **LLM gateway (LiteLLM):** one interface in front of every model, with usage limits and cost guardrails.

## Matching: data first, AI second

The shortlist is computed from data with rules anyone can read ([ADR 0001](adr/0001-data-first-matching.md)). The AI never ranks schools and never states a number that isn't in our data.

**What the AI does:**

- turns the student's free text into a structured profile, which the student checks and corrects before anything is computed;
- explains the shortlist in plain words, quoting the numbers and rules that put each school there;
- answers questions from our data with links (retrieval-augmented generation), and says "I don't know" when retrieval finds nothing.

**The first rules** (a starting point to tune in phase 1, not a final answer):

| Label           | Rule                                                                                                                                  |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| Reach           | Admission rate under 20%, or the student's test score below the school's 25th percentile                                              |
| Safety          | Admission rate of 50% or more, and the student's score at or above the school's 75th percentile                                       |
| Match           | Everything else with enough data                                                                                                      |
| Not enough data | Admission rate missing, or the student has a score and the school publishes no score range: the school is listed apart, never labeled |

The "or" in the Reach rule is deliberate: a score below a school's 25th percentile makes admission unlikely even where most applicants get in, and calling a school a reach when it isn't costs the student less than the reverse. A student without a test score is matched on the admission rate alone, can't get a Safety label, and the explanation says why.

Admission rates in public data cover all applicants. Rates for international applicants are usually lower and rarely published, so every label says so.

Score ranges come from enrolled students who sent a score. At test-optional schools, students with lower scores often don't send one, so the ranges run high. Labels at those schools say so too.

## Cost: unknown is not zero

A student's budget is usually the first filter, so the real yearly cost is part of the first version:

```
yearly cost = tuition + required fees + housing + other living costs
```

Some sources publish tuition and required fees as one amount (`tuition_and_fees`). It then stands for the first two parts, and is never added to either of them.

Housing and other living costs are the on-campus figures. When a school doesn't publish both, and publishes both off campus, the off-campus pair is used instead and the cost is always shown as based on off-campus estimates. On-campus and off-campus parts are never mixed in one total.

Aid is shown separately and is never subtracted unless the school publishes aid for international students.

If any part of the cost is missing, the total is **unknown**. An unknown total is never "within budget", never "cheaper" and never left out of the explanation ([ADR 0003](adr/0003-provenance-and-unknown-values.md)).

**First test case** (suggested by @amit-timalsina in [discussion 1](https://github.com/codehubbers/next-step-ai/discussions/1)). It runs against both the shortlist and its explanation, before any real data is imported:

|              | School A | School B |
| ------------ | -------- | -------- |
| Tuition      | $18,000  | $16,000  |
| Living costs | missing  | $5,000   |
| Aid          | missing  | missing  |

With a $20,000 yearly budget, school B shows $21,000 before aid and is over budget. School A shows "housing cost unknown". The test fails if A gets a "within budget" badge, or if the explanation calls A the cheaper school.

**Second test case** (suggested by @Ziqian-Huang0607): school C publishes aid, but only for domestic students. Its cost is shown without that aid, and the explanation never calls C affordable because of it.

## AI cost and models

- **Default model:** a small model behind LiteLLM, with rate limits, so the free experience doesn't need an API key. Most high-school students won't have one. With no accounts in phase 1, limits apply per browser session and per IP address; they become per user when accounts arrive in phase 2.
- **Bring your own key (BYOK), optional, phase 2:** a student or a school can plug in their own key for a larger model or higher limits. Every model call goes through the LiteLLM gateway, with or without a user's key, so the conversation, the explanations and the questions follow one path. The key travels with each request; it is never logged, and it is only stored, encrypted, if the user saves it to an account. A user's key raises the limits but doesn't remove them, and the same safety rules apply. Which calls a key covers, how it is stored and what happens when it fails are settled in [ADR 0006](adr/0006-bring-your-own-key.md).
- **Most requests don't need a model at all:** matching, comparison and checklists are data and rules. Only the profile conversation, the explanations and the questions call the gateway.
- **No rotating between free APIs:** answers become inconsistent and it can break providers' terms.

## Data model

The model lives in [`packages/data-model`](../packages/data-model), and [ADR 0007](adr/0007-data-model.md) records why it looks this way.

| Table               | Holds                                                                                                                                                                                            |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `school`            | Name, country, region, city, coordinates, official website                                                                                                                                       |
| `school_identifier` | The id each source gives a school (for example the Scorecard unit id)                                                                                                                            |
| `fact_field`        | The fields a fact can have, with their kind (amount, number, rate, text) and unit                                                                                                                |
| `school_fact`       | One value per row: the field, the value or "unknown", its currency or language, the applicant type it applies to, the academic year, the source URL and when it was fetched                      |
| `requirement`       | Tests, documents and minimum scores, per school and per applicant type (domestic or international)                                                                                               |
| `deadline`          | Round (early, regular, rolling) and its number when a school runs it twice, date, time zone, academic year, source                                                                               |
| `country_rule`      | What a country's rules mean for an international student (visa, work during and after study, scholarship eligibility) and what living there costs (rent, commute), each with its official source |
| `source_chunk`      | Passages of official pages, with their embedding and the model that made it, so an explanation can quote its source                                                                              |
| `ingestion_run`     | Each run of an ingestion job: source, start, end, counts and the error when it failed                                                                                                            |

Keeping facts as rows instead of columns lets every single number carry its own source, date and year, and lets a value be missing without being zero. The database itself refuses a value without a source, an unknown stored as a number, an amount without a currency and a text without a language. Every text a student reads has a language field, and every amount a currency, so translation and other currencies don't need a new schema later.

## Personal data

- **No account in phase 1:** the profile lives in the browser session. Accounts arrive in phase 2, for saving checklists.
- **No documents stored:** no transcripts, test reports or passport scans.
- **Nothing personal in logs or analytics.** Model prompts are not logged with the student's profile.
- **Minors and consent:** accounts are 13+. An account for a user under the age of digital consent in their country of residence needs verifiable parental consent (without document uploads) plus the student's own assent before anything is saved on a server; age is computed from an in-memory age entry that is discarded, never a stored date of birth. Consent copy, country thresholds, verification and deletion rules are specified in [ADR 0008](adr/0008-minors-consent-and-data-protection.md). Accounts in [#52](https://github.com/codehubbers/next-step-ai/issues/52) must not store a minor's profile in production until ADR 0008 is approved and its pre-storage enforcement checklist (including legal review, DPIA and CRIA) has passed.
- **Optional background fields and free text:** background lives in optional nullable typed `Profile` fields (allowlist in ADR 0008: new `nationality` as an ISO `CountryCode`, plus existing `curriculum` when saved to an account) with per-field opt-in, envelope encryption, individual deletion and confirmation before copying from chat. `what_matters` is treated as possibly sensitive, session-only by default, never checked by an LLM detector, and saved only as explicitly confirmed text or confirmed keywords — leaving it out never blocks saving a plan. Details in [ADR 0008](adr/0008-minors-consent-and-data-protection.md).
- **External AI model providers:** prompts and included profile/background details leave our servers and are processed by an external provider under that provider's own policies. We keep our own storage/logging promise separate from third-party processing and show the shared retention and non-liability notice (scoped to the fullest extent permitted by law, with provider policy links next to both the notice and the provider picker) before background is shared and in BYOK settings — [ADR 0008](adr/0008-minors-consent-and-data-protection.md). Only providers in ADR 0008's `minor_eligible` allowlist may serve under-18 accounts.
