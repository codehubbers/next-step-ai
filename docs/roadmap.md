# Roadmap

## Phases

| Phase       | What                                                                                                                    | Done when                                                                                                                                 |
| ----------- | ----------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| 0. Docs     | Vision, journey, architecture, data sources, ground rules, first decisions                                              | These documents are merged and the open questions below have an owner                                                                     |
| 1. MVP      | Profile conversation, US shortlist from College Scorecard, real cost per school, explanations with sources. No accounts | A student can go from the conversation to a sourced shortlist, and the [first test case](architecture.md#cost-unknown-is-not-zero) passes |
| 2. Planning | Checklists and timelines, accounts, BYOK, UK data, scholarships open to international students, the keyword fit pass ([ADR 0004](adr/0004-fit-is-filters-and-labels.md)) | A student can save a plan and see what to do this week                                                                                    |
| 3. More     | Canada and Australia, a graduate section, a multi-language interface, the full comparison view                          |                                                                                                                                           |

## Who is on what

Taken in [discussion 1](https://github.com/codehubbers/next-step-ai/discussions/1). Anyone can join a workstream; say so in the thread or on Discord.

| Workstream                                                   | People                                     |
| ------------------------------------------------------------ | ------------------------------------------ |
| Phase 0 docs                                                 | @MikeCHOKKI                                |
| LLM gateway (LiteLLM), BYOK, rate limits and cost guardrails | @Ziqian-Huang0607                          |
| College Scorecard ingestion                                  | @Ziqian-Huang0607                          |
| Data model, matching rules, retrieval (RAG)                  | @MikeCHOKKI                                |
| Applicant's view                                             | @MikeCHOKKI, and anyone who applied abroad |
| Web app (Next.js)                                            | open                                       |

## Open questions

- **Profile conversation:** how do we convert grades between systems without pretending to be exact? Phase 1 doesn't need to: it stores grades exactly as the student gives them, with their system (US GPA, percentage, A-levels, IB, or other with a note), and converts nothing, because the first matching rules don't use grades ([#11](https://github.com/codehubbers/next-step-ai/issues/11)). Conversion needs a decision before any rule uses grades.
- **Default model:** which small model, and what limits keep the free tier sustainable?
- **Hosting:** where do the app, the API and the database run, and who pays for the default model?
- **Hand-entered data:** how is a value entered by a contributor reviewed before students see it?
- **Accounts and minors:** which consent flow do we need before accounts ship in phase 2?