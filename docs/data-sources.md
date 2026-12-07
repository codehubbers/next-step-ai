# Data sources

## The rules

- **Official sources first:** government datasets and documents published by the schools themselves. Rankings and forums are not sources of facts.
- **Provenance on every value:** each value keeps its source URL, the date we fetched it and the academic year it applies to ([ADR 0003](adr/0003-provenance-and-unknown-values.md)).
- **Idempotent ingestion:** running a job twice gives the same result. A job can be re-run after a failure without creating duplicates.
- **Licenses checked before ingestion:** a source whose terms forbid reuse is linked to, not copied.
- **Stale data is visible:** a value older than one admission cycle is marked as such, not silently shown as current.

## United States

### College Scorecard

The U.S. Department of Education's dataset, available through an API with a free api.data.gov key. It is the first source we ingest, because it is official, structured and covers almost every US institution.

- **What we use:** admission rate, SAT and ACT ranges, tuition and fees, cost of attendance, size, location, outcomes.
- **Limits:** the net price figures are computed for students who receive federal aid, which international students can't get. We can show tuition and cost of attendance, but not Scorecard's net price, as the cost for an international student.

### Common Data Set

A standard questionnaire many US schools fill in and publish every year, usually as a PDF on their institutional research page.

- **What we use:** admission figures (section C), yearly expenses (section G) and financial aid, including aid to international students (section H).
- **Limits:** one document per school per year, in varying formats. Extraction needs care, and each extracted value keeps a link to the page it came from. We start with the schools that appear most in shortlists, not with all of them.

## United Kingdom

- **Discover Uni dataset:** official open data on UK courses, published under the Open Government Licence. A candidate first source for courses and costs. Its fields and terms are to be confirmed before we build on it.
- **UCAS:** the admissions service most UK undergraduates apply through. Course search has no open API, so we link to it for deadlines and entry requirements rather than copying it, unless we get permission.

## Canada and Australia

Data is spread across provinces, states and individual schools. A hand-picked list of schools, with values entered by contributors and each one linked to its official page, is enough to start. Same provenance rules as everywhere else.

## Open questions

- How often should each source be refreshed? Probably yearly for Scorecard and the Common Data Set, and around each cycle's deadlines for deadline pages.
- Who reviews hand-entered values, and how? A second contributor checking each source link seems like the minimum.
