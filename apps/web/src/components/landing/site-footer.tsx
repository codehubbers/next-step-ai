import Link from "next/link";
import { GraduationCap } from "lucide-react";

export function SiteFooter() {
  return (
    <footer className="border-t border-border/70">
      <div className="mx-auto flex max-w-7xl flex-col gap-5 px-5 py-8 text-sm text-muted-foreground sm:px-8 md:flex-row md:items-center md:justify-between lg:px-10">
        <Link
          href="/"
          className="inline-flex items-center gap-2 font-semibold text-foreground"
        >
          <GraduationCap className="size-5" aria-hidden="true" />
          next step.ai
        </Link>
        <p>Clearer information. More confident decisions.</p>
        <p>© {process.env.NEXT_PUBLIC_BUILD_YEAR ?? "2027"} Next Step AI</p>
      </div>
    </footer>
  );
}
