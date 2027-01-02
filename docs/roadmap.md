# Roadmap

## Phases

| Phase       | What                                                                                                                    | Done when                                                                                                                                 |
| ----------- | ----------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| 0. Docs     | Vision, journey, architecture, data sources, ground rules, first decisions                                              | These documents are merged and the open questions below have an owner                                                                     |
| 1. MVP      | Profile conversation, US shortlist from College Scorecard, real cost per school, explanations with sources. No accounts | A student can go from the conversation to a sourced shortlist, and the [first test case](architecture.md#cost-unknown-is-not-zero) passes |
| 2. Planning | Checklists and timelines, accounts, BYOK, UK data, scholarships open to international students, the keyword fit pass ([ADR 0004](adr/0004-fit-is-filters-and-labels.md)) | A student can save a plan and see what to do this week                                                                                    |
| 3. More     | Canada and Australia, a graduate section, a multi-language interface, the full comparison view                          |                                                                                                                                           |

Phase 2's scope and sequencing were settled in [discussion 36](https://github.com/codehubbers/next-step-ai/discussions/36) and tracked in the [`Phase 2 · Planning` milestone](https://github.com/codehubbers/next-step-ai/milestone/3) ([#51](https://github.com/codehubbers/next-step-ai/issues/51)–[#65](https://github.com/codehubbers/next-step-ai/issues/65)). Core order: consent ([#51](https://github.com/codehubbers/next-step-ai/issues/51)) and the deadline-source decision ([#55](https://github.com/codehubbers/next-step-ai/issues/55)) → accounts ([#52](https://github.com/codehubbers/next-step-ai/issues/52)) → checklists ([#53](https://github.com/codehubbers/next-step-ai/issues/53)) and plan pages ([#54](https://github.com/codehubbers/next-step-ai/issues/54)). Fit facts and the keyword pass ([#56](https://github.com/codehubbers/next-step-ai/issues/56), [#57](https://github.com/codehubbers/next-step-ai/issues/57)) and cross-cutting decisions ([#63](https://github.com/codehubbers/next-step-ai/issues/63)–[#65](https://github.com/codehubbers/next-step-ai/issues/65)) run in parallel; finishing Phase 1 stays the priority for people already on it.

## Who is on what

Taken in [discussion 1](https://github.com/codehubbers/next-step-ai/discussions/1) and updated with Phase 2 claims in [discussion 36](https://github.com/codehubbers/next-step-ai/discussions/36). Anyone can join a workstream; say so in the thread or on Discord.

| Workstream                                                       | People                                                        |
| ---------------------------------------------------------------- | ------------------------------------------------------------- |
| Phase 0 docs                                                     | @MikeCHOKKI                                                   |
| LLM gateway (LiteLLM), BYOK, rate limits and cost guardrails      | @Ziqian-Huang0607                                             |
| College Scorecard ingestion                                      | @Ziqian-Huang0607 (Phase 2 fit facts in [#56](https://github.com/codehubbers/next-step-ai/issues/56): @MikeCHOKKI) |
| Data model, matching rules, retrieval (RAG)                      | @MikeCHOKKI                                                   |
| Applicant's view                                                 | @MikeCHOKKI, and anyone who applied abroad                    |
| Web app (Next.js)                                                | @pratham-ak2004, @NOUHABL                                     |

Other Phase 2 owners named in discussion 36: consent ADR ([#51](https://github.com/codehubbers/next-step-ai/issues/51)) @Ziqian-Huang0607; checklists and timelines model + API ([#53](https://github.com/codehubbers/next-step-ai/issues/53)) @Hannan-10. The remaining Phase 2 issues are open to pick up in the milestone.

## Open questions

- **Profile conversation:** how do we convert grades between systems without pretending to be exact? Phase 1 doesn't need to: it stores grades exactly as the student gives them, with their system (US GPA, percentage, A-levels, IB, or other with a note), and converts nothing, because the first matching rules don't use grades ([#11](https://github.com/codehubbers/next-step-ai/issues/11)). Conversion needs a decision before any rule uses grades — agreed in [discussion 36](https://github.com/codehubbers/next-step-ai/discussions/36) to keep grade conversion out of Phase 2 unless a matching rule is separately proposed to use it.
- **Default model:** which small model, and what limits keep the free tier sustainable? Tracked in [#64](https://github.com/codehubbers/next-step-ai/issues/64).
- **Hosting:** where do the app, the API and the database run, and who pays for the default model? Tracked in [#63](https://github.com/codehubbers/next-step-ai/issues/63).
- **Hand-entered data:** how is a value entered by a contributor reviewed before students see it? Tracked in [#65](https://github.com/codehubbers/next-step-ai/issues/65).
- **Accounts and minors:** consent flow, background-field protection and LLM retention notice are proposed in [ADR 0008](adr/0008-minors-consent-and-data-protection.md) ([#51](https://github.com/codehubbers/next-step-ai/issues/51)). Accounts in [#52](https://github.com/codehubbers/next-step-ai/issues/52) must not store a minor's profile in production until ADR 0008 is approved and its enforcement checklist passes (legal review, DPIA/CRIA, parental-consent verification). Default-model provider choice in [#64](https://github.com/codehubbers/next-step-ai/issues/64) is also bounded by ADR 0008's minor-eligible provider rules.
