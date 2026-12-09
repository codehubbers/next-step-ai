# Vision

## The problem

Applying to a university abroad is hard for anyone. It's harder for a student whose school has no counselor who knows foreign systems, whose grades use another scale, and whose family has never been through it. They often find out about a requirement too late: a test that needed booking two months ahead, a translation that takes three weeks, a deadline that already passed.

Paid consultants fill that gap for those who can afford them. General-purpose chatbots try to, but they make up admission rates and deadlines with full confidence, and a wrong deadline can cost a student a whole year.

## Who it's for

- **First:** international high-school students applying to undergraduate programs in the US, the UK, Canada and Australia.
- **Also:** the people helping them, such as parents, teachers and older siblings, who need to understand the plan too.
- **Later:** graduate applicants (see the [roadmap](roadmap.md)).

## The student's journey

1. **Tell us about you.** A short conversation about grades (and the grading system they use), curriculum, test scores, budget, intended major and target countries. It also asks one open question — what matters to you beyond grades and cost? — and keeps the answer for later. No account needed to start.
2. **See your shortlist.** Reach, match and safety schools, each with a plain "why this school" and links to where every number comes from.
3. **Compare.** Side by side: real yearly cost, admission rate, test requirements, aid for international students.
4. **Find your keyword.** Optional, once a shortlist exists: the saved answer becomes two or three things the student wants from the place — a close-knit community, a big city, who's on campus — and the shortlist and its explanations are read through them. Fit filters and explains; it never scores (see [ADR 0004](adr/0004-fit-is-filters-and-labels.md)).
5. **Plan.** A checklist and a timeline per school: tests, documents, recommenders, deadlines, and how long each step really takes.
6. **Ask.** Questions answered from our data, with sources, and an honest "I don't know" when we don't have the answer.

## Ground rules

These hold for every feature. A pull request that breaks one needs a decision record first.

- **Every number has a source.** Admission rates, costs and deadlines link to where they came from and when we fetched them.
- **Unknown is not zero.** A missing cost or deadline is shown as unknown, never filled in, guessed or counted as zero.
- **The AI explains, it doesn't decide.** The shortlist comes from data and visible rules ([ADR 0001](adr/0001-data-first-matching.md)).
- **We don't write essays for students.** Feedback and questions, yes. A personal statement that isn't theirs can get an application rejected.
- **The student decides.** We show options and trade-offs, we don't pick for them.
- **Personal data stays minimal.** Many users are minors. No transcripts, passport scans or other documents are stored in the first versions.

## What we won't build (for now)

- An application portal. Students apply on the universities' own systems; we help them get there prepared.
- Admission predictions shown as percentages. We don't have the data to back a number like "72% chance", and a fake precise number does more harm than a clear reach/match/safety label.
- Essay writing or rewriting.
- Paid placement of schools in the shortlist.