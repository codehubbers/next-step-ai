# next-step-ai

An open-source admissions guide for international high-school students, built in the open by [codehubbers](https://github.com/codehubbers).

> **Status: phase 1, MVP.** We are currently working on MVP. Current progress includes base scaffold for [UI](/apps/web/), [API](/apps/api/), shared [data model](/packages/data-model/), and [worker](/apps/worker/)

## The idea

Take an international student from "I have no idea where to apply" to "I have a shortlist, a checklist and my deadlines", and explain every suggestion with a source.

The shortlist comes from real data and simple rules anyone can read. The AI turns what the student writes into a profile, explains the results in plain words and answers questions from our data, with links. When we don't know something, it says so.

## Read first

| Document                                                 | What it covers                                                         |
| -------------------------------------------------------- | ---------------------------------------------------------------------- |
| [Vision](docs/vision.md)                                 | Who it's for, the student's journey, ground rules, what we won't build |
| [Architecture](docs/architecture.md)                     | Services, matching rules, the AI's role, cost, personal data           |
| [Data sources](docs/data-sources.md)                     | Where school data comes from and how we keep track of it               |
| [Applicant's view](docs/applicant-view.md)               | What applying abroad really takes: documents, lead times, costs        |
| [Roadmap](docs/roadmap.md)                               | Phases, who is on what, open questions                                 |
| [Decisions](docs/adr/)                                   | Short records of the choices we made and why                           |
| [Wiki](https://github.com/codehubbers/next-step-ai/wiki) | Guided onboarding, setup, rules, data sources and project status       |

## Contributing

1. Ideas and open questions go to [Discussions](https://github.com/codehubbers/next-step-ai/discussions).
2. Once a thread settles, the outcome is written down: a change to these docs, or a short decision record in `docs/adr/` for a choice we don't want to re-argue.
3. Work is then tracked in [Issues](https://github.com/codehubbers/next-step-ai/issues), and every change goes through a reviewed pull request.

Install the [Lefthook CLI](https://lefthook.dev/install/) and run this from the repository root:

```sh
lefthook install
```

Run all configured checks with:

```sh
lefthook run pre-commit --all-files
```

Hooks format and lint staged files, skip `apps/web/src/components/ui/`, and may stage fixes. Install web dependencies with `cd apps/web && bun install`; worker Ruff is included from its `dev` extra.

We expect contributers to follow commit message formats for quick easy understanding of changes. Refer [commit-message-format.md](https://gist.github.com/develar/273e2eb938792cf5f86451fbac2bcd51) to get started

## How we work

Say hi in **#next-step-ai** on our Discord: https://discord.gg/NW2YZACf4k

You don't need to be an AI engineer to help. If you went through admissions abroad, or helped someone who did, your experience is exactly what the [applicant's view](docs/applicant-view.md) needs.

## License

[MIT](LICENSE)
