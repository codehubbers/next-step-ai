"use client";

import { useSessionStorage } from "@/hooks/use-sessionstorage";
import { ModeToggle } from "@/components/common/theme-toggle";
import { Button } from "@/components/ui/button";

export default function Home() {
  const [note, setNote, clearNote] = useSessionStorage(
    "session-storage-demo",
    "",
  );

  return (
    <section className="mx-auto flex min-h-screen w-full max-w-3xl flex-col px-5 py-10 sm:px-8 sm:py-14">
      <header className="mb-12 flex items-start justify-between gap-5">
        <div>
          <p className="text-sm font-medium text-muted-foreground">
            Interaction test
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
            Theme and session storage
          </h1>
        </div>
        <ModeToggle />
      </header>

      <div className="max-w-2xl">
        <p className="text-muted-foreground">
          Change the theme with the menu. The text below is saved for this tab.
        </p>

        <section className="mt-8 rounded-xl border bg-card p-5 sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="session-note" className="text-sm font-medium">
              Session value
            </label>
            <span className="text-xs text-muted-foreground">
              Saves as you type
            </span>
          </div>
          <textarea
            id="session-note"
            className="mt-3 min-h-36 w-full resize-y rounded-md border border-input bg-background px-3 py-2.5 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            placeholder="Type a value, then reload to test persistence."
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p role="status" className="text-sm text-muted-foreground">
              {note.length > 0
                ? `${note.length} characters saved for this tab.`
                : "No value stored yet."}
            </p>
            <Button
              variant="outline"
              onClick={clearNote}
              disabled={note.length === 0}
            >
              Clear saved value
            </Button>
          </div>
        </section>

        <p className="mt-5 text-sm text-muted-foreground">
          Reload this page to confirm the value is restored. Session storage is
          cleared when this tab&apos;s session ends.
        </p>
      </div>
    </section>
  );
}
