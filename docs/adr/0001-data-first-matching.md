# 1. Data and rules build the shortlist, the AI explains it

Status: proposed
Date: 2026-12-07
Comes out of: [discussion 1 (architecture and ideas)](https://github.com/codehubbers/next-step-ai/discussions/1)

## Context

The core of the product is a shortlist of schools for a student. The obvious way to build it in an "AI" project is to hand the student's profile to a language model and ask for schools.

That fails on exactly the facts that matter most. Language models state admission rates, test score ranges, costs and deadlines with full confidence and no source, and they get them wrong. For a student, a wrong deadline can cost a whole year, and a wrong cost can mean applying to schools the family can't pay for. The answers also change from one run to the next, so two students with the same profile could get different lists.

## Decision

The shortlist is computed from our data with rules that are written down in the [architecture](../architecture.md#matching-data-first-ai-second) and shown to the student. The language model:

- turns the student's free text into a structured profile, which the student checks before anything is computed;
- explains the computed shortlist, quoting the numbers and rules behind each school;
- answers questions from our data with links, and says it doesn't know when the data doesn't cover the question.

The model never ranks schools, never adds a school the rules didn't select, and never states a number that isn't in our data.

## Consequences

- The same profile always gives the same shortlist, and every label can be traced back to a rule and a source.
- The rules are simple at first and need tuning against real cases. They live in the open, so anyone can question them in a pull request.
- Most requests don't call a model at all, which keeps the free tier cheap (see [ADR 0002](0002-stack.md)).
- Schools without enough data are listed apart instead of being guessed. The shortlist is less complete than a chatbot's, and more honest.
