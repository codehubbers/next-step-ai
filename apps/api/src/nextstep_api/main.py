from fastapi import FastAPI

from nextstep_api import profile

# One schema per model in /openapi.json (no Profile-Input / Profile-Output split), so the web
# app generates a single type for each contract.
app = FastAPI(title="Next Step AI API", version="0.1.0", separate_input_output_schemas=False)
app.include_router(profile.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: the process is up and serving requests."""
    return {"status": "ok"}
