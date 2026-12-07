# 3. Every value carries its source, and unknown is never zero

Status: proposed
Date: 2026-12-07
Comes out of: [discussion 1 (architecture and ideas)](https://github.com/codehubbers/next-step-ai/discussions/1)

## Context

Students and parents will make expensive decisions from the numbers we show: where to apply, how much to budget, when to book a test. Those numbers come from several sources, change every year, and are often incomplete. A school may publish its tuition but not its housing costs.

Two failures are easy to build by accident. A number with no source can't be checked or corrected. A missing value that silently becomes zero makes a school look cheaper than it is: in the test case raised in the discussion, a school with no housing estimate came out "within budget" while a fully documented school didn't.

## Decision

- Every value stored about a school keeps its source URL, the date we fetched it and the academic year it applies to. The product shows the source next to the value.
- A missing value is stored and shown as unknown. It is never filled with zero, a default or an estimate.
- Any total that depends on an unknown value is itself unknown. An unknown total is never "within budget", never "cheaper" and never left out of an explanation.
- The test case from the discussion ([architecture](../architecture.md#cost-unknown-is-not-zero)) is part of the test suite from the first matching commit, and runs against both the shortlist and the explanation.

## Consequences

- Facts are stored one value per row with their provenance, not as columns on a school table. Queries are a little longer to write.
- Some schools will show "unknown" more often than a competitor's site would. That is the point.
- Ingestion jobs must record provenance, and hand-entered values must link to their official page.
- Stale values can be detected and flagged, since every value knows its year and fetch date.
