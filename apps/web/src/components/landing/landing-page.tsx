import {
  ArrowRight,
  ArrowUpRight,
  BookOpenCheck,
  Check,
  CircleHelp,
  Compass,
  GraduationCap,
  Globe2,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { SiteHeader } from "./site-header";
import { SiteFooter } from "./site-footer";

const steps = [
  {
    number: "01",
    title: "Tell us about your goals",
    description:
      "Share your academic background, interests, budget and what matters to you in a university.",
    icon: Compass,
  },
  {
    number: "02",
    title: "Review your profile",
    description:
      "Check the information we understood and correct anything before a shortlist is calculated.",
    icon: BookOpenCheck,
  },
  {
    number: "03",
    title: "Explore sourced options",
    description:
      "See university options with clear labels, costs and links to the information behind them.",
    icon: GraduationCap,
  },
];

const principles = [
  "Every published number should have a source.",
  "Missing information stays unknown — never silently becomes zero.",
  "Clear rules determine the shortlist; AI helps explain it.",
];

export function LandingPage() {
  return (
    <div className="min-h-screen bg-background">
      <SiteHeader />

      <main>
        <section className="relative isolate overflow-hidden">
          <div className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_top_right,var(--color-muted),transparent_55%)]" />
          <div className="mx-auto grid max-w-7xl gap-14 px-5 pb-20 pt-16 sm:px-8 sm:pb-24 sm:pt-20 lg:grid-cols-[1.08fr_0.92fr] lg:items-center lg:px-10 lg:pb-28 lg:pt-24">
            <div className="max-w-2xl">
              <div className="mb-7 inline-flex items-center gap-2 rounded-full border border-border bg-card/80 px-3.5 py-2 text-xs font-medium text-muted-foreground shadow-sm">
                <Sparkles
                  className="size-3.5 text-foreground"
                  aria-hidden="true"
                />
                A clearer way to plan your next step
              </div>

              <h1 className="text-4xl font-semibold leading-[1.08] tracking-[-0.045em] text-foreground sm:text-5xl lg:text-6xl">
                Your future is
                <span className="block text-muted-foreground">
                  worth a clearer plan.
                </span>
              </h1>

              <p className="mt-7 max-w-xl text-base leading-8 text-muted-foreground sm:text-lg">
                Exploring universities abroad can feel overwhelming. Next Step
                AI helps you organize your goals and explore options with
                transparent information and sources you can check.
              </p>

              <div className="mt-9 flex flex-col gap-3 sm:flex-row">
                <a
                  href="#how-it-works"
                  className="inline-flex h-12 items-center justify-center gap-2 rounded-full bg-primary px-6 text-sm font-semibold text-primary-foreground shadow-sm transition-transform hover:-translate-y-0.5"
                >
                  See how it works
                  <ArrowRight className="size-4" aria-hidden="true" />
                </a>
                <a
                  href="#our-approach"
                  className="inline-flex h-12 items-center justify-center gap-2 rounded-full border border-border bg-card px-6 text-sm font-semibold text-foreground transition-colors hover:bg-muted"
                >
                  Our approach
                  <ArrowUpRight className="size-4" aria-hidden="true" />
                </a>
              </div>

              <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-3 text-xs text-muted-foreground">
                <span className="inline-flex items-center gap-2">
                  <ShieldCheck className="size-4" /> Sources matter
                </span>
                <span className="inline-flex items-center gap-2">
                  <CircleHelp className="size-4" /> Unknown means unknown
                </span>
                <span className="inline-flex items-center gap-2">
                  <Globe2 className="size-4" /> International students
                </span>
              </div>
            </div>

            <div className="mx-auto w-full max-w-xl">
              <div className="rounded-[2rem] border border-border bg-card p-4 shadow-[0_24px_80px_-32px_rgba(0,0,0,0.22)] sm:p-6">
                <div className="flex items-center justify-between border-b border-border pb-4">
                  <div>
                    <p className="text-xs font-medium text-muted-foreground">
                      YOUR NEXT STEP
                    </p>
                    <p className="mt-1 text-sm font-semibold">
                      A plan built around you
                    </p>
                  </div>
                  <span className="rounded-full bg-muted px-3 py-1 text-xs text-muted-foreground">
                    A simple process
                  </span>
                </div>

                <div className="space-y-3 py-5">
                  <div className="rounded-2xl bg-muted/70 p-4">
                    <p className="text-xs font-medium text-muted-foreground">
                      START WITH YOUR STORY
                    </p>
                    <p className="mt-2 text-lg font-semibold tracking-tight">
                      What would you like to study?
                    </p>
                    <div className="mt-4 flex flex-wrap gap-2">
                      {["Engineering", "Business", "Arts & humanities"].map(
                        (item) => (
                          <span
                            key={item}
                            className="rounded-full border border-border bg-background px-3 py-2 text-xs text-muted-foreground"
                          >
                            {item}
                          </span>
                        ),
                      )}
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-2xl border border-border p-4">
                      <Compass className="size-5 text-muted-foreground" />
                      <p className="mt-3 text-sm font-semibold">
                        Your priorities
                      </p>
                      <p className="mt-1 text-xs leading-5 text-muted-foreground">
                        Goals, budget and preferences
                      </p>
                    </div>
                    <div className="rounded-2xl border border-border p-4">
                      <BookOpenCheck className="size-5 text-muted-foreground" />
                      <p className="mt-3 text-sm font-semibold">Your profile</p>
                      <p className="mt-1 text-xs leading-5 text-muted-foreground">
                        Review before matching
                      </p>
                    </div>
                  </div>

                  <div className="rounded-2xl border border-dashed border-border p-4">
                    <div className="flex items-center gap-2 text-sm font-medium">
                      <ShieldCheck className="size-4 text-muted-foreground" />
                      Information you can verify
                    </div>
                    <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
                      University facts are presented with their source and the
                      year they apply to.
                    </p>
                  </div>
                </div>
                <div className="flex items-center justify-between border-t border-border pt-4 text-xs text-muted-foreground">
                  <span>One step at a time</span>
                  <span className="inline-flex items-center gap-1">
                    <Check className="size-3.5" /> Student-led decisions
                  </span>
                </div>
              </div>
              <p className="mt-4 text-center text-xs text-muted-foreground">
                An illustrative preview of the experience — not a live matching
                result.
              </p>
            </div>
          </div>
        </section>

        <section
          id="how-it-works"
          className="scroll-mt-20 border-y border-border/70 bg-muted/30"
        >
          <div className="mx-auto max-w-7xl px-5 py-20 sm:px-8 lg:px-10 lg:py-24">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                How it works
              </p>
              <h2 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">
                From a big question to a clearer next step.
              </h2>
              <p className="mt-4 leading-7 text-muted-foreground">
                The first experience is designed to help you share what matters,
                check your profile and understand the options supported by the
                available data.
              </p>
            </div>

            <div className="mt-12 grid gap-4 md:grid-cols-3">
              {steps.map(({ number, title, description, icon: Icon }) => (
                <article
                  key={number}
                  className="rounded-3xl border border-border bg-card p-6 sm:p-7"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-muted-foreground">
                      {number}
                    </span>
                    <span className="flex size-11 items-center justify-center rounded-2xl bg-muted">
                      <Icon className="size-5" aria-hidden="true" />
                    </span>
                  </div>
                  <h3 className="mt-8 text-lg font-semibold tracking-tight">
                    {title}
                  </h3>
                  <p className="mt-3 text-sm leading-7 text-muted-foreground">
                    {description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section id="our-approach" className="scroll-mt-20">
          <div className="mx-auto grid max-w-7xl gap-12 px-5 py-20 sm:px-8 lg:grid-cols-2 lg:items-center lg:px-10 lg:py-24">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                Built on clarity
              </p>
              <h2 className="mt-4 max-w-xl text-3xl font-semibold tracking-tight sm:text-4xl">
                AI can help explain. Evidence should lead.
              </h2>
              <p className="mt-5 max-w-xl leading-7 text-muted-foreground">
                A university decision deserves more than a confident-sounding
                guess. Our approach separates sourced facts and transparent
                rules from AI-generated explanations.
              </p>
            </div>

            <div className="rounded-3xl border border-border bg-card p-6 sm:p-8">
              <ul className="space-y-6">
                {principles.map((principle) => (
                  <li key={principle} className="flex gap-4">
                    <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-muted">
                      <Check className="size-4" aria-hidden="true" />
                    </span>
                    <span className="text-sm leading-7">{principle}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section id="coverage" className="scroll-mt-20 bg-muted/30">
          <div className="mx-auto max-w-7xl px-5 py-16 sm:px-8 lg:px-10 lg:py-20">
            <div className="rounded-3xl border border-border bg-card p-7 sm:p-10">
              <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
                <div className="max-w-2xl">
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                    Phase 1 coverage
                  </p>
                  <h2 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">
                    Start with a clear scope.
                  </h2>
                  <p className="mt-3 leading-7 text-muted-foreground">
                    The first shortlist is based on United States data from the
                    College Scorecard. Other destinations are not yet supported
                    by the matching experience.
                  </p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-2 rounded-full border border-border bg-muted px-4 py-2 text-sm font-medium">
                  <Globe2 className="size-4" /> United States
                </span>
              </div>
              <p className="mt-7 border-t border-border pt-5 text-sm font-medium">
                United States — available; other destinations — coming later.
              </p>
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-7xl px-5 py-16 sm:px-8 lg:px-10 lg:py-20">
          <div className="rounded-3xl bg-primary px-7 py-10 text-primary-foreground sm:px-10 sm:py-12">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] opacity-70">
                Your journey starts with a conversation
              </p>
              <h2 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">
                Make your next step an informed one.
              </h2>
              <p className="mt-4 leading-7 opacity-80">
                Take the time to understand your options, the information behind
                them and the questions worth asking next.
              </p>
              <a
                href="/conversation"
                className="mt-7 inline-flex h-11 items-center gap-2 rounded-full bg-background px-5 text-sm font-semibold text-foreground transition-transform hover:-translate-y-0.5"
              >
                Start your journey <ArrowRight className="size-4" />
              </a>
            </div>
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}
