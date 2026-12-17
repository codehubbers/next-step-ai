"""Command line entry point for the Scorecard ingestion job."""

from __future__ import annotations

import argparse
import os
import sys

from .db import make_session
from .ingest import run_scorecard_job
from .scorecard import ScorecardClient


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingest College Scorecard data into the catalog schema."
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="SQLAlchemy URL (or set DATABASE_URL).",
    )
    args = parser.parse_args(argv)
    if not args.database_url:
        parser.error("--database-url or DATABASE_URL is required")
    session = make_session(args.database_url)()
    run = run_scorecard_job(session, ScorecardClient())
    print(f"done: {run.schools_seen} schools, {run.facts_written} facts, run id {run.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
