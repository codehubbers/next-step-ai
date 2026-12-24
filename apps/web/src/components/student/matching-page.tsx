"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Check,
  CircleHelp,
  Database,
  GraduationCap,
  ShieldCheck,
} from "lucide-react";
import { useStudentProfile } from "@/context/student-profile-context";
import { StudentHeader } from "./student-header";

export function MatchingPage() {
  const router = useRouter();
  const { profile, isConfirmed } = useStudentProfile();

  useEffect(() => {
    if (!isConfirmed) {
      router.replace("/profile");
    }
  }, [isConfirmed, router]);

  if (!isConfirmed) {
    return null;
  }

  return (
    <div className="min-h-screen bg-background">
      <StudentHeader />

      <main className="mx-auto max-w-3xl px-5 py-12 sm:px-8 sm:py-16">
        <div className="flex size-14 items-center justify-center rounded-2xl bg-muted">
          <GraduationCap className="size-7" />
        </div>

        <p className="mt-8 text-xs font-semibold uppercase tracking-[0.16em] text-muted-foreground">
          Your next step
        </p>

        <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">
          Your profile is ready, {profile.fullName.split(" ")[0]}.
        </h1>

        <p className="mt-4 max-w-2xl leading-7 text-muted-foreground">
          You&apos;ve completed the first part of your journey. The next stage
          is to compare your profile with reliable university information.
        </p>

        <section className="mt-10 rounded-3xl border border-border bg-card p-6 shadow-sm sm:p-8">
          <div className="flex items-center gap-3">
            <span className="flex size-10 items-center justify-center rounded-full bg-muted">
              <Check className="size-5" />
            </span>
            <div>
              <p className="text-sm font-semibold">Profile confirmed</p>
              <p className="text-xs text-muted-foreground">
                Your information is ready for the next stage.
              </p>
            </div>
          </div>

          <div className="my-7 ml-5 h-8 border-l border-dashed border-border" />

          <div className="flex items-center gap-3">
            <span className="flex size-10 items-center justify-center rounded-full border border-border bg-background">
              <Database className="size-5 text-muted-foreground" />
            </span>
            <div>
              <p className="text-sm font-semibold">
                University data and matching
              </p>
              <p className="text-xs text-muted-foreground">
                Requires the matching service to be connected.
              </p>
            </div>
          </div>

          <div className="mt-8 rounded-2xl border border-border bg-muted/40 p-5">
            <div className="flex items-center gap-2">
              <CircleHelp className="size-4 text-muted-foreground" />
              <p className="text-sm font-semibold">
                Matching is not connected yet
              </p>
            </div>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              This frontend milestone does not calculate university matches.
              We will connect the official university data and deterministic
              matching rules before showing a shortlist.
            </p>
          </div>
        </section>

        <div className="mt-6 flex gap-3 rounded-2xl border border-border p-5">
          <ShieldCheck className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
          <p className="text-sm leading-6 text-muted-foreground">
            We will not invent admission chances, university costs or
            recommendations. University information must be supported by
            traceable sources.
          </p>
        </div>

        <div className="mt-9 flex flex-col gap-3 sm:flex-row">
          <Link
            href="/profile"
            className="inline-flex h-12 items-center justify-center rounded-full border border-border px-6 text-sm font-semibold transition-colors hover:bg-muted"
          >
            Review my profile
          </Link>
          <Link
            href="/"
            className="inline-flex h-12 items-center justify-center gap-2 rounded-full bg-primary px-6 text-sm font-semibold text-primary-foreground transition-opacity hover:opacity-90"
          >
            Back to home
            <ArrowRight className="size-4" />
          </Link>
        </div>
      </main>
    </div>
  );
}

