import Link from "next/link";
import { GraduationCap } from "lucide-react";

export function StudentHeader() {
  return (
    <header className="border-b border-border bg-background/90">
      <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-5 sm:px-8">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <GraduationCap className="size-5" />
          </span>
          <span className="font-semibold tracking-tight">
            next step<span className="text-muted-foreground">.ai</span>
          </span>
        </Link>
        <span className="text-xs text-muted-foreground">
          Your university journey
        </span>
      </div>
    </header>
  );
}
