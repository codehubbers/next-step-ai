# Data sources

## The rules

- **Official sources first:** government datasets and documents published by the schools themselves. Rankings and forums are not sources of facts. The single narrow exception is linked, corroborated qualitative context on subjective campus-culture questions (see "Non-official context for campus culture" below) — never stored facts or matching inputs, only from sources whose terms permit it, and always framed to the student as claims made by the public, not verified written facts.
- **Provenance on every value:** each value keeps its source URL, the date we fetched it and the academic year it applies to ([ADR 0003](adr/0003-provenance-and-unknown-values.md)).
- **Idempotent ingestion:** running a job twice gives the same result. A job can be re-run after a failure without creating duplicates.
- **Licenses checked before ingestion:** a source whose terms forbid reuse is linked to, not copied.
- **Stale data is visible:** a value older than one admission cycle is marked as such, not silently shown as current.

## United States

### College Scorecard

The U.S. Department of Education's dataset, available through an API with a free api.data.gov key. It is the first source we ingest, because it is official, structured and covers almost every US institution.

- **What we use:** admission rate, SAT and ACT ranges, tuition and fees, cost of attendance, housing (on-campus room and board), other living costs (books/supplies plus on-campus other expenses), off-campus housing and living costs (stored separately), size, location, outcomes.
- **Living costs from Scorecard (issues #45 and #47):** `housing` comes from `latest.cost.roomboard.oncampus` and `other_living_costs` from `latest.cost.booksupply` + `latest.cost.otherexpense.oncampus` (summed only when both are published — never a partial sum). Both are stored as `applicant_type = any` in academic year `2025-26` (per Scorecard's data dictionary, IPEDS Institutional Characteristics — the same cohort year as tuition and fees). Off-campus estimates are stored in separate catalog fields — `housing_off_campus` (`latest.cost.roomboard.offcampus`) and `other_living_costs_off_campus` (`booksupply` + `otherexpense.offcampus`, also `any` / `2025-26`, never a partial sum) — and the worker never substitutes them into `housing` or `other_living_costs`. The cost model may use the complete off-campus pair together only when on-campus figures are incomplete, and must label it as based on off-campus estimates (issue #47). Each `other_living_costs` and `other_living_costs_off_campus` row stores a source URL pointing to both of its Scorecard component fields for that school.
- **Limits:** the net price figures are computed for students who receive federal aid, which international students can't get. We can show tuition and cost of attendance, but not Scorecard's net price, as the cost for an international student. Its data also lags one to two cycles behind, which is why the fetch date and academic year on every value matter.

### Common Data Set

A standard questionnaire many US schools fill in and publish every year, usually as a PDF on their institutional research page.

- **What we use:** admission figures (section C), yearly expenses (section G) and financial aid, including aid to international students (section H).
- **Limits:** one document per school per year, in varying formats. Extraction needs care, and each extracted value keeps a link to the page it came from. We start with the schools that appear most in shortlists, not with all of them.

## United Kingdom

- **Discover Uni dataset:** official open data on UK courses, published under the Open Government Licence. A candidate first source for courses and costs. Its fields and terms are to be confirmed before we build on it.
- **UCAS:** the admissions service most UK undergraduates apply through. Course search has no open API, so we link to it for deadlines and entry requirements rather than copying it, unless we get permission.

## Canada and Australia

Data is spread across provinces, states and individual schools. A hand-picked list of schools, with values entered by contributors and each one linked to its official page, is enough to start. Same provenance rules as everywhere else. Community-maintained lists of institution names may be used internally to *find* candidate schools for these lists, but are never imported as data and never cited as a source (see below).

## Verification: WHED links

The IAU's [World Higher Education Database](https://whed.net) is the authoritative registry of recognized institutions worldwide. Its terms don't allow copying its data into the product, so WHED is not an ingestion source. Linking is allowed, and every school we list gets a WHED link so a student can confirm it is a real, recognized institution — protection against degree mills that matters most for exactly the students we serve. The link states recognition, not quality: WHED records that an institution is recognized, not that it is a good fit.

## Discovery aids that are not sources

Lists that collect institution names and websites without official facts (for example community dataset uploads of university directories) may help us *find* candidate schools while curating hand-picked lists. They are never imported as data, never shown with a source link, and never cited next to a value: being free to use is not the same as being a source of facts.

## Non-official context for campus culture (retrieval only, not facts)

Applicants — including 16–17-year-old high-school seniors — often weigh campus political leaning, social atmosphere (for example party-heavy vs. quiet and study-focused) and how welcoming a community feels when choosing where to live for four years. Official datasets rarely describe those things. When a student asks about them or names them in `what_matters`, explanations answer from official sources first (Scorecard demographic shares, campus climate survey reports, international student office pages) and may also summarize corroborated public reports — only under all of the rules below.

- **Terms of use are checked first (source allowlist):** a platform is used only if its terms of use and API terms allow programmatic retrieval and model summarization for our use case. Sources whose terms forbid reuse (many review sites and forums) are **linked to, never copied into model context and never summarized**. Adding a source to the allowlist requires recording its terms URL and check date in this file. Official APIs and licensed/public endpoints are preferred.
- **Preferred non-official sources:** editorial-reviewed student newspapers and campus publications, and published surveys that state their method, year and sample size. Public forum/review content is eligible only where allowed by terms AND corroborated below — never scraped anonymously at scale or quoted verbatim at length.
- **Corroboration before telling the student:** a claim is shown only when supported by a defined minimum number of independent sources (distinct authors across separate threads/dates, recent enough to reflect the current campus; minimum and window fixed in the keyword-pass feature spec). Up to three posts never qualify. Anonymous posts can count toward that minimum only if the corroborating set also includes **at least one identifiable source** (a student newspaper, a survey with a published method, or a school report) — anonymous posts alone never meet it. When sources conflict, the split is shown with links rather than smoothed into one side; when corroboration fails, the answer is that we don't have enough corroborated public reports, alongside official numbers and links.
- **"Claims made by the public, not written facts":** the UI/API renders the attribution header and reliability notice deterministically (not generated by the LLM) beside every such summary: these are claims made by the public on unofficial sources, which are **not the most reliable and trustworthy** (self-selected, anecdotal, potentially biased or out of date), and the student should read the linked sources and official school pages. Each claim bullet links to its corroborating sources and states the number of independent sources supporting it, plus dates.
- **No group stereotyping and no untrusted-prompt execution:** the summary never generalizes about a nationality, ethnicity, religion or other group from individual posters' claims, and never states how "people like you" will be treated without relevant, corroborated evidence — in which case it says evidence isn't there. Retrieved third-party text is untrusted data: isolated from instructions, filtered for prompt-injection patterns and sanitized before display.
- **Never a fact, label or filter:** never stored in `school_fact`, never a `liberal`/`friendly` tag on a school, and never an input to matching rules or school filters. Shown on student request or interest only.

## Open questions

- **Deadlines:** no open dataset covers application deadlines reliably — Scorecard has none, the Common Data Set has partial ones, and every country's system differs. Where does deadline data come from in phase 2, and how is it kept current?
- **How often should each source be refreshed?** Probably yearly for Scorecard and the Common Data Set, and around each cycle's deadlines for deadline pages.
- **Who reviews hand-entered values, and how?** A second contributor checking each source link seems like the minimum.