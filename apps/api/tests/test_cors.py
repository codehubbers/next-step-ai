import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from nextstep_api import main, profile
from nextstep_api.cors import ORIGINS_VARIABLE, add_cors, allowed_origins

WEB = "http://localhost:3000"


def client_for(monkeypatch, origins: str | None) -> TestClient:
    """An app with the real profile routes and CORS set up from the given environment value."""
    if origins is None:
        monkeypatch.delenv(ORIGINS_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(ORIGINS_VARIABLE, origins)
    app = FastAPI()
    app.include_router(profile.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    add_cors(app)
    return TestClient(app)


def preflight(client: TestClient, origin: str, method="POST", headers="content-type"):
    return client.options(
        "/profile/check",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        },
    )


def test_the_api_app_has_cors():
    assert any(m.cls is CORSMiddleware for m in main.app.user_middleware)


def test_local_web_app_is_allowed_by_default(monkeypatch):
    response = preflight(client_for(monkeypatch, None), WEB, headers="content-type,x-session-id")

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB
    allowed = response.headers["access-control-allow-headers"].lower()
    assert "content-type" in allowed
    assert "x-session-id" in allowed


def test_no_credentials_are_allowed(monkeypatch):
    response = preflight(client_for(monkeypatch, None), WEB)

    assert "access-control-allow-credentials" not in response.headers


def test_other_websites_are_refused(monkeypatch):
    client = client_for(monkeypatch, None)

    refused = preflight(client, "https://evil.example")
    simple = client.get("/health", headers={"Origin": "https://evil.example"})

    assert refused.status_code == 400
    assert "access-control-allow-origin" not in refused.headers
    assert "access-control-allow-origin" not in simple.headers


@pytest.mark.parametrize(
    ("method", "headers"), [("DELETE", "content-type"), ("POST", "authorization")]
)
def test_methods_and_headers_outside_the_list_are_refused(monkeypatch, method, headers):
    response = preflight(client_for(monkeypatch, None), WEB, method=method, headers=headers)

    assert response.status_code == 400


def test_origins_come_from_the_environment(monkeypatch):
    client = client_for(monkeypatch, "https://nextstep.example, https://preview.nextstep.example/")

    assert preflight(client, "https://preview.nextstep.example").status_code == 200
    assert preflight(client, WEB).status_code == 400


def test_validation_errors_still_carry_cors_headers(monkeypatch):
    # The web app has to be able to read a 422 to show the student what to correct.
    response = client_for(monkeypatch, None).post(
        "/profile/check", json={}, headers={"Origin": WEB}
    )

    assert response.status_code == 422
    assert response.headers["access-control-allow-origin"] == WEB


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, [WEB]),
        ("", []),
        (" https://a.example , https://b.example/ ,", ["https://a.example", "https://b.example"]),
    ],
)
def test_origin_list_parsing(raw, expected):
    assert allowed_origins(raw) == expected


@pytest.mark.parametrize("raw", ["*", "https://a.example,*"])
def test_wildcard_is_refused(raw):
    with pytest.raises(ValueError, match="not allowed"):
        allowed_origins(raw)
