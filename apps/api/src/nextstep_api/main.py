import math
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from nextstep_api import profile
from nextstep_api.cors import add_cors

# One schema per model in /openapi.json (no Profile-Input / Profile-Output split), so the web
# app generates a single type for each contract.
app = FastAPI(title="Next Step AI API", version="0.1.0", separate_input_output_schemas=False)
app.include_router(profile.router)
add_cors(app)


def _json_safe(value: Any) -> Any:
    """NaN and Infinity as text ("nan", "inf"), since JSON has no way to write them."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's own 422, except that a rejected NaN or Infinity is echoed back as text.

    The default handler repeats each bad input in the response, and a raw NaN there makes
    the error itself fail with a 500.
    """
    return JSONResponse(
        status_code=422,
        content={"detail": _json_safe(jsonable_encoder(exc.errors()))},
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: the process is up and serving requests."""
    return {"status": "ok"}
