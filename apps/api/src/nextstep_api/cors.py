"""Which web pages may call the API from a browser (CORS), issue #29.

The browser calls the API directly (option A on #29), so the API sees each student's real IP for
the gateway's per-IP limits (#10). Browsers block those cross-origin calls unless the API names
the page's origin, so the allowed origins come from the environment: where the web app is hosted
is still an open question in docs/roadmap.md.
"""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

ORIGINS_VARIABLE = "NEXTSTEP_API_CORS_ORIGINS"
DEFAULT_ORIGINS = "http://localhost:3000"  # `next dev` in apps/web

# Only what the web app sends. X-Session-Id carries the browser session the gateway (#10)
# limits by; without it, the preflight for gateway-backed endpoints fails.
ALLOWED_METHODS = ["GET", "POST"]
ALLOWED_HEADERS = ["Content-Type", "X-Session-Id"]


def allowed_origins(raw: str | None) -> list[str]:
    """Parse a comma-separated origin list; unset means the local web app, empty means none.

    A wildcard is refused: it would let any website call the API from a student's browser.
    """
    if raw is None:
        raw = DEFAULT_ORIGINS
    origins = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError(f"{ORIGINS_VARIABLE} must list origins; '*' is not allowed")
    return origins


def add_cors(app: FastAPI) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(os.environ.get(ORIGINS_VARIABLE)),
        allow_methods=ALLOWED_METHODS,
        allow_headers=ALLOWED_HEADERS,
        # Phase 1 has no accounts or cookies; phase 2 revisits this with exact origins.
        allow_credentials=False,
    )
