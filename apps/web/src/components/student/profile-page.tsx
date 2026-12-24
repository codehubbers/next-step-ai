"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Pencil,
} from "lucide-react";
import { useStudentProfile } from "@/context/student-profile-context";
import { StudentHeader } from "./student-header";
import type { StudentProfile } from "@/types/student";

const fields: {
  key: keyof StudentProfile;
  label: string;
  placeholder: string;
}[] = [
  { key: "fullName", label: "Full name", placeholder: "Your full name" },
  {
    key: "countryOfResidence",
    label: "Country of residence",
    placeholder: "Your country",
  },
  {
    key: "educationLevel",
    label: "Education level",
    placeholder: "Your current education level",
  },
  {
    key: "graduationYear",
    label: "Expected graduation year",
    placeholder: "e.g. 2027",
  },
  {
    key: "intendedMajor",
    label: "Intended field of study",
    placeholder: "e.g. Computer Science",
  },
  {
    key: "academicScore",
    label: "Academic results",
    placeholder: "e.g. 15/20",
  },
  {
    key: "annualBudget",
    label: "Approximate annual budget (USD)",
    placeholder: "e.g. 20000",
  },
  {
    key: "campusPreference",
    label: "Campus preference",
    placeholder: "Your preference",
  },
];

export function ProfilePage() {
  const router = useRouter();
  const {
    profile,
    updateProfile,
    isProfileComplete,
    setIsConfirmed,
  } = useStudentProfile();

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(profile);

  function startEditing() {
    setDraft(profile);
    setEditing(true);
  }

  function saveEdits() {
    updateProfile(draft);
    setEditing(false);
  }

  function confirmProfile() {
    if (!isProfileComplete) return;

    setIsConfirmed(true);
    router.push("/matching");
  }

  return (
    <div className="min-h-screen bg-background">
      <StudentHeader />

      <main className="mx-auto max-w-3xl px-5 py-10 sm:px-8 sm:py-14">
        <Link
          href="/conversation"
          className="inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-4" />
          Back to conversation
        </Link>

        <div className="mt-9">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-muted-foreground">
            Your profile
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">
            Let&apos;s make sure we got it right.
          </h1>
          <p className="mt-4 max-w-2xl leading-7 text-muted-foreground">
            Review the information below. You can edit any answer before
            confirming your profile.
          </p>
        </div>

        <section className="mt-9 rounded-3xl border border-border bg-card p-6 shadow-sm sm:p-8">
          <div className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-lg font-semibold">Academic profile</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Information provided by you
              </p>
            </div>

            {!editing && (
              <button
                type="button"
                onClick={startEditing}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-full border border-border px-4 text-sm font-medium transition-colors hover:bg-muted"
              >
                <Pencil className="size-4" />
                Edit answers
              </button>
            )}
          </div>

          <div className="mt-6 grid gap-x-8 gap-y-6 sm:grid-cols-2">
            {fields.map((field) => (
              <div key={field.key}>
                <label
                  htmlFor={field.key}
                  className="text-xs font-medium text-muted-foreground"
                >
                  {field.label}
                </label>

                {editing ? (
                  <input
                    id={field.key}
                    value={draft[field.key]}
                    placeholder={field.placeholder}
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        [field.key]: event.target.value,
                      }))
                    }
                    className="mt-2 h-11 w-full rounded-xl border border-border bg-background px-3 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/15"
                  />
                ) : (
                  <p className="mt-2 break-words text-sm font-medium">
                    {profile[field.key] || "Not provided"}
                  </p>
                )}
              </div>
            ))}
          </div>

          {editing && (
            <div className="mt-8 flex flex-col-reverse gap-3 border-t border-border pt-6 sm:flex-row sm:justify-end">
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="h-11 rounded-full border border-border px-5 text-sm font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={saveEdits}
                className="h-11 rounded-full bg-primary px-5 text-sm font-semibold text-primary-foreground hover:opacity-90"
              >
                Save changes
              </button>
            </div>
          )}
        </section>

        <div className="mt-6 rounded-2xl border border-border bg-muted/40 p-5">
          <div className="flex gap-3">
            <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
            <div>
              <p className="text-sm font-semibold">
                Your information, your decision
              </p>
              <p className="mt-1 text-sm leading-6 text-muted-foreground">
                Your profile is used to prepare the next step. It is not
                submitted to universities and does not represent an admission
                decision.
              </p>
            </div>
          </div>
        </div>

        <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-muted-foreground">
            {isProfileComplete
              ? "All profile fields are complete."
              : "Some information is missing. Return to the conversation to complete it."}
          </p>

          <button
            type="button"
            onClick={confirmProfile}
            disabled={!isProfileComplete || editing}
            className="inline-flex h-12 items-center justify-center gap-2 rounded-full bg-primary px-6 text-sm font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Confirm my profile
            <ArrowRight className="size-4" />
          </button>
        </div>
      </main>
    </div>
  );
}



