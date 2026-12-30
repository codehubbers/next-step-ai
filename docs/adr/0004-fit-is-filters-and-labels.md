# 4. Fit is filters and labels, never a score

Status: proposed
Date: 2026-12-08
Comes out of: [discussion 3 (beyond grades: fit and the student's keyword)](https://github.com/codehubbers/next-step-ai/discussions/3)

## Context

A student lives at their university for four years. Whether the place fits them — the community, the setting, who else is on campus — can matter as much as whether they get in, and no dataset answers "will I feel at home". The temptation in an "AI" product is to compute a single "fit percentage" per school. That number would be made up: it mixes facts, taste and missing data into one figure that looks precise and isn't, and it breaks the promise of [ADR 0001](0001-data-first-matching.md) that nothing the product shows is invented.

At the same time, several things a student means by "fit" are facts, published by official sources, and [ADR 0003](0003-provenance-and-unknown-values.md) already tells us how to carry them.

## Decision

- The shortlist still comes only from the grade and cost rules of [ADR 0001](0001-data-first-matching.md). Fit never ranks schools and never adds a school the rules didn't select.
- The profile conversation asks one open question — what matters to you beyond grades and cost? — and keeps the answer. Once a first shortlist exists, an optional "keyword" pass turns that answer into two or three things the student wants from the place, and the shortlist and its explanations are read through them.
- Fit aspects are shown only as facts with provenance, and only where an official source exists: setting, size, the share of undergraduates who are international students, the share of students living on campus, Greek life share, and the gender split of undergraduates. The two undergraduate shares are what College Scorecard publishes (`UGDS_NRA`, `UGDS_MEN` / `UGDS_WOMEN`, degree-seeking undergraduates only) and are labeled with that scope. A ratio for a specific program is a ratio of degrees awarded (all the per-program data we have) and is labeled as such.
- Where a student asks something we can only answer from unstructured official pages (dining options, student life), the answer comes from retrieval with a link, like everything else; those pages never become labels we attach to schools.
- There is no fit score, no "x% match", and no ranking by fit. A missing fit fact is unknown, never a guess ([ADR 0003](0003-provenance-and-unknown-values.md)).
- This lands in phase 2, next to checklists and accounts (see the [roadmap](../roadmap.md)).

## Consequences

- No change to the data model: fit facts are rows in `school_fact` like every other value, with source, year and fetch date.
- In phase 2, fit facts appear on the shortlist cards, each with its source next to it. Fit columns come with the full comparison view in phase 3 (see the [roadmap](../roadmap.md)).
- The keyword pass is one of the features that calls the gateway, so it counts toward the usage limits of [ADR 0002](0002-stack.md); it is optional, so the free tier works without it.
- Some things students care about most (food, the feel of a city) stay unanswered as facts for now. That is deliberate: we answer them from official pages with a link, or say we don't know.