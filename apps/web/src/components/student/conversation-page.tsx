"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  GraduationCap,
  MessageCircle,
} from "lucide-react";
import { useStudentProfile } from "@/context/student-profile-context";
import { StudentHeader } from "./student-header";
import type { StudentProfile } from "@/types/student";

const countryCodes = `
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ
BA BB BD BE BF BG BH BI BJ BL BM BN BO BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ
DE DJ DK DM DO DZ
EC EE EG EH ER ES ET
FI FJ FK FM FO FR
GA GB GD GE GF GG GI GL GM GN GP GQ GR GT GU GW GY
HK HN HR HT HU
ID IE IL IN IQ IR IS IT
JE JM JO JP
KE KG KH KI KM KN KP KR KW KY KZ
LA LB LC LI LK LS LT LU LV LY
MA MC MD ME MF MG MH MK ML MM MN MO MQ MR MT MU MV MW MX MY MZ
NA NC NE NF NG NI NL NO NP NR NZ
OM
PA PE PF PG PH PK PL PM PN PR PS PT PW PY
QA
RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ
TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ
UA UG UM US UY UZ
VA VC VE VG VI VN VU
WF WS
YE YT
ZA ZM ZW
`.trim().split(/\s+/);

const countryNames = new Intl.DisplayNames(["en"], {
  type: "region",
});

const countries = countryCodes
  .map((code) => ({
    code,
    name: countryNames.of(code) ?? code,
  }))
  .sort((a, b) => a.name.localeCompare(b.name));

type Question = {
  key: keyof StudentProfile;
  title: string;
  description: string;
  placeholder: string;
  options?: string[];
};

const questions: Question[] = [
  {
    key: "fullName",
    title: "First, what should we call you?",
    description: "Let's start with a name for your student profile.",
    placeholder: "Your full name",
  },
  {
    key: "countryOfResidence",
    title: "Where are you currently living?",
    description: "This helps us understand your educational context.",
    placeholder: "e.g. Algeria",
  },
  {
    key: "educationLevel",
    title: "What is your current education level?",
    description: "Choose the option that best describes your situation.",
    placeholder: "Select your education level",
    options: [
      "High school — 10th grade",
      "High school — 11th grade",
      "High school — 12th grade",
      "High school graduate",
      "Other",
    ],
  },
  {
    key: "graduationYear",
    title: "When do you expect to graduate?",
    description: "An approximate year is fine.",
    placeholder: "e.g. 2027",
  },
  {
    key: "intendedMajor",
    title: "What would you like to study?",
    description: "You can be specific or describe a broad area of interest.",
    placeholder: "e.g. Computer Science",
  },
  {
    key: "academicScore",
    title: "How would you describe your academic results?",
    description:
      "Enter your average and grading scale. If you are unsure, you can write that too.",
    placeholder: "e.g. 15/20 or 3.6/4.0",
  },
  {
    key: "annualBudget",
    title: "What is your approximate annual budget?",
    description:
      "Include tuition and living expenses if possible. Enter an amount in USD.",
    placeholder: "e.g. 20000",
  },
  {
    key: "campusPreference",
    title: "What kind of campus would you prefer?",
    description: "Choose what sounds closest to your ideal environment.",
    placeholder: "Select a preference",
    options: [
      "Large university",
      "Small college",
      "No preference",
      "Not sure yet",
    ],
  },
];

export function ConversationPage() {
  const router = useRouter();
  const { profile, updateProfile } = useStudentProfile();
  const [currentStep, setCurrentStep] = useState(0);
  const [answer, setAnswer] = useState(profile[questions[0].key]);

  const question = questions[currentStep];
  const progress = ((currentStep + 1) / questions.length) * 100;
  const isLastStep = currentStep === questions.length - 1;

  function goNext() {
    const cleanedAnswer = answer.trim();

    if (!cleanedAnswer) return;

    updateProfile({ [question.key]: cleanedAnswer });

    if (isLastStep) {
      router.push("/profile");
      return;
    }

    const nextStep = currentStep + 1;
    setCurrentStep(nextStep);
    setAnswer(profile[questions[nextStep].key]);
  }

  function goBack() {
    if (currentStep === 0) {
      router.push("/");
      return;
    }

    const previousStep = currentStep - 1;
    setCurrentStep(previousStep);
    setAnswer(profile[questions[previousStep].key]);
  }

  return (
    <div className="min-h-screen bg-background">
      <StudentHeader />

      <main className="mx-auto flex max-w-3xl flex-col px-5 pb-16 pt-8 sm:px-8 sm:pt-12">
        <div className="mb-8 flex items-center justify-between">
          <button
            onClick={goBack}
            className="inline-flex items-center gap-2 text-sm text-muted-foreground transition-colors hover:text-foreground"
          >
            <ArrowLeft className="size-4" />
            Back
          </button>
          <span className="text-sm text-muted-foreground">
            Step {currentStep + 1} of {questions.length}
          </span>
        </div>

        <div className="mb-10 h-1.5 overflow-hidden rounded-full bg-muted">
          <div
            className="h-full rounded-full bg-primary transition-all duration-300"
            style={{ width: `${progress}%` }}
          />
        </div>

        <div className="mb-8 flex items-center gap-3">
          <span className="flex size-11 items-center justify-center rounded-2xl bg-muted">
            <MessageCircle className="size-5" />
          </span>
          <div>
            <p className="text-sm font-semibold">Let&apos;s get to know you</p>
            <p className="text-xs text-muted-foreground">
              Your answers stay in this browser session.
            </p>
          </div>
        </div>

        <section className="rounded-3xl border border-border bg-card p-6 shadow-sm sm:p-9">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-muted-foreground">
            About you
          </p>

          <h1 className="mt-4 text-2xl font-semibold tracking-tight sm:text-3xl">
            {question.title}
          </h1>

          <p className="mt-3 leading-7 text-muted-foreground">
            {question.description}
          </p>

          <div className="mt-8">
            {question.options ? (
              <div className="grid gap-3">
                {question.options.map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => setAnswer(option)}
                    className={`flex min-h-14 items-center justify-between rounded-xl border px-4 py-3 text-left text-sm transition-colors ${
                      answer === option
                        ? "border-primary bg-muted font-medium"
                        : "border-border hover:bg-muted/60"
                    }`}
                  >
                    {option}
                    {answer === option && <Check className="size-4" />}
                  </button>
                ))}
              </div>
            ) : question.key === "countryOfResidence" ? (
              <select
                autoFocus
                value={answer}
                onChange={(event) => setAnswer(event.target.value)}
                className="h-14 w-full rounded-xl border border-border bg-background px-4 text-base outline-none transition-shadow focus:border-primary focus:ring-2 focus:ring-primary/15"
              >
                <option value="" disabled>Select your country</option>
                {countries.map((country) => (
                  <option key={country.code} value={country.name}>
                    {country.name}
                  </option>
                ))}
              </select>
            ) : (
              <input
                autoFocus
                value={answer}
                onChange={(event) => setAnswer(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") goNext();
                }}
                placeholder={question.placeholder}
                className="h-14 w-full rounded-xl border border-border bg-background px-4 text-base outline-none transition-shadow placeholder:text-muted-foreground/60 focus:border-primary focus:ring-2 focus:ring-primary/15"
              />
            )}
          </div>

          <div className="mt-9 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-muted-foreground">
              You can review and edit your answers next.
            </p>

            <button
              type="button"
              onClick={goNext}
              disabled={!answer.trim()}
              className="inline-flex h-12 items-center justify-center gap-2 rounded-full bg-primary px-6 text-sm font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {isLastStep ? "Review my profile" : "Continue"}
              <ArrowRight className="size-4" />
            </button>
          </div>
        </section>

        <p className="mt-6 text-center text-xs leading-6 text-muted-foreground">
          <GraduationCap className="mr-1 inline size-4" />
          Your decisions remain yours. Nothing is submitted to a university.
        </p>
      </main>
    </div>
  );
}
