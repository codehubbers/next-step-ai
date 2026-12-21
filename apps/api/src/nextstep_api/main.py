from fastapi import FastAPI

app = FastAPI(title="Next Step AI API", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: the process is up and serving requests."""
    return {"status": "ok"}
