import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from nextstep_api import gateway as gateway_module
from nextstep_api.gateway import (
    Caller,
    Gateway,
    GatewayConfig,
    GatewayLimitExceeded,
    GatewayUnavailable,
    add_gateway_exception_handlers,
)

MESSAGES = [{"role": "user", "content": "Explain this school to me"}]
CALLER = Caller(session_id="session-abcdef123456", ip="203.0.113.10")


class FakeClock:
    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def fake_response(text: str = "Here is a sourced answer.", prompt: int = 50, completion: int = 25):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion),
        model="test-model-2026",
    )


@pytest.fixture
def llm_calls(monkeypatch):
    """Replace LiteLLM's network call and pricing with deterministic in-memory fakes."""
    calls: list[dict] = []
    behaviour = {"fail_with": None, "prompt_tokens": 50, "completion_tokens": 25}
    # $0.00001 per prompt token and $0.00002 per completion token -> 50+25 tokens costs $0.001.
    pricing = {"prompt_per_token": 0.00001, "completion_per_token": 0.00002}

    async def fake_acompletion(**kwargs):
        calls.append(kwargs)
        if behaviour["fail_with"] is not None:
            raise behaviour["fail_with"]
        await asyncio.sleep(0)
        return fake_response(
            prompt=behaviour["prompt_tokens"], completion=behaviour["completion_tokens"]
        )

    def fake_cost_per_token(*, model, prompt_tokens, completion_tokens):
        return (
            prompt_tokens * pricing["prompt_per_token"],
            completion_tokens * pricing["completion_per_token"],
        )

    def fake_completion_cost(*, completion_response):
        u = completion_response.usage
        return fake_cost_per_token(
            model="test", prompt_tokens=u.prompt_tokens, completion_tokens=u.completion_tokens
        )

    monkeypatch.setattr(gateway_module.litellm, "acompletion", fake_acompletion)
    monkeypatch.setattr(gateway_module.litellm, "cost_per_token", fake_cost_per_token)
    monkeypatch.setattr(gateway_module.litellm, "completion_cost", fake_completion_cost)
    monkeypatch.setattr(gateway_module.litellm, "token_counter", lambda *, model, messages: 50)
    return SimpleNamespace(calls=calls, behaviour=behaviour, pricing=pricing)


def run(coro):
    return asyncio.run(coro)


# One path through LiteLLM, with per-call guardrails.


def test_call_goes_through_litellm_with_limits_and_reconciles_spend(llm_calls):
    config = GatewayConfig(model="gpt-4o-mini", api_key="sk-secret", max_tokens_per_call=800)
    gw = Gateway(config)

    result = run(gw.complete(MESSAGES, CALLER, max_tokens=2000))

    assert len(llm_calls.calls) == 1
    sent = llm_calls.calls[0]
    assert sent["model"] == "gpt-4o-mini"
    assert sent["messages"] == MESSAGES
    assert sent["max_tokens"] == 800  # clamped to the ceiling, not 2000
    assert sent["timeout"] == config.timeout_seconds
    assert sent["num_retries"] == 0  # one gateway call never becomes two provider calls
    assert sent["api_key"] == "sk-secret"
    assert result.text == "Here is a sourced answer."
    assert result.model == "test-model-2026"
    assert (result.prompt_tokens, result.completion_tokens) == (50, 25)
    assert result.cost_usd == pytest.approx(0.001)
    # Reservation was replaced by actuals: 50 + 25 = 75 tokens, not 50 + 800.
    assert gw._events[f"s:{CALLER.session_id}"][0].tokens == 75
    assert sum(gw._daily_spend.values()) == pytest.approx(0.001)


def test_call_without_configured_key_lets_litellm_read_its_own_env(llm_calls):
    gw = Gateway(GatewayConfig(api_key=None))

    run(gw.complete(MESSAGES, CALLER))

    assert "api_key" not in llm_calls.calls[0]


def test_non_positive_max_tokens_makes_no_model_call(llm_calls):
    gw = Gateway(GatewayConfig())
    with pytest.raises(ValueError):
        run(gw.complete(MESSAGES, CALLER, max_tokens=0))
    with pytest.raises(ValueError):
        run(gw.complete([], CALLER))
    assert llm_calls.calls == []


# Per-session and per-IP limits.


def test_session_request_limit_blocks_one_session_not_another_on_the_same_ip(llm_calls):
    gw = Gateway(GatewayConfig(session_requests_per_window=2, ip_requests_per_window=10))
    other_session_same_ip = Caller(session_id="other-session-98765", ip=CALLER.ip)

    run(gw.complete(MESSAGES, CALLER))
    run(gw.complete(MESSAGES, CALLER))
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, CALLER))
    assert err.value.reason == "session_request_limit"
    assert err.value.retry_after_seconds >= 1
    assert len(llm_calls.calls) == 2  # refused call never reaches the provider

    run(gw.complete(MESSAGES, other_session_same_ip))
    assert len(llm_calls.calls) == 3


def test_ip_request_limit_catches_rotating_session_ids(llm_calls):
    gw = Gateway(GatewayConfig(session_requests_per_window=10, ip_requests_per_window=3))

    for i in range(3):
        run(gw.complete(MESSAGES, Caller(session_id=f"session-{i:024d}", ip=CALLER.ip)))
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, Caller(session_id="session-fresh-0001", ip=CALLER.ip)))
    assert err.value.reason == "ip_request_limit"
    assert len(llm_calls.calls) == 3

    # A different IP is unaffected.
    run(gw.complete(MESSAGES, Caller(session_id="session-fresh-0001", ip="198.51.100.7")))
    assert len(llm_calls.calls) == 4


def test_window_expiry_resets_limits_and_prunes_stale_keys(llm_calls):
    clock = FakeClock()
    gw = Gateway(
        GatewayConfig(session_requests_per_window=1, ip_requests_per_window=10, window_seconds=60),
        clock=clock,
    )
    run(gw.complete(MESSAGES, CALLER))
    with pytest.raises(GatewayLimitExceeded):
        run(gw.complete(MESSAGES, CALLER))

    clock.advance(61)
    run(gw.complete(MESSAGES, CALLER))
    assert len(llm_calls.calls) == 2

    # Far in the future with nobody calling: once pruned on the next call, old keys are gone.
    clock.advance(120)
    run(gw.complete(MESSAGES, CALLER))
    for key in gw._events:
        assert all(e.timestamp > clock() - 60 for e in gw._events[key])


# Cost guardrails: token budgets and daily USD budget.


def test_session_token_budget_blocks_before_calling_the_provider(llm_calls):
    # 50 reserved prompt tokens + 80 max tokens = 130 per call reservation.
    gw = Gateway(
        GatewayConfig(
            session_tokens_per_window=150,
            ip_tokens_per_window=1000,
            max_tokens_per_call=80,
        )
    )
    run(gw.complete(MESSAGES, CALLER))  # reconciles to 75 actual tokens
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, CALLER))  # 75 + 130 > 150
    assert err.value.reason == "session_token_limit"
    assert len(llm_calls.calls) == 1


def test_ip_token_budget_spans_sessions_on_the_same_ip(llm_calls):
    gw = Gateway(
        GatewayConfig(
            session_tokens_per_window=1000,
            ip_tokens_per_window=210,
            max_tokens_per_call=80,
        )
    )
    run(gw.complete(MESSAGES, Caller(session_id="session-one-000001", ip=CALLER.ip)))
    run(gw.complete(MESSAGES, Caller(session_id="session-two-000002", ip=CALLER.ip)))
    # Each reconciled to 75 tokens, so two fit (150). A third 130-token reservation would
    # reserve 280 in total (> 210) across the two sessions on this IP.
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, Caller(session_id="session-three-00003", ip=CALLER.ip)))
    assert err.value.reason == "ip_token_limit"
    assert len(llm_calls.calls) == 2


def test_daily_usd_budget_is_shared_across_everyone_and_resets_next_utc_day(llm_calls):
    clock = FakeClock(now=1_700_000_000.0)
    # Each call costs 50*1e-5 + 25*2e-5 = $0.001 actual; reservation with 80 max tokens is
    # 50*1e-5 + 80*2e-5 = $0.0021. Five sequential calls reach $0.005 spent; before the 5th the
    # check is $0.004 + $0.0021 = $0.0061 (fits $0.0065); before a 6th it is $0.0071 (> $0.0065).
    gw = Gateway(GatewayConfig(daily_budget_usd=0.0065, max_tokens_per_call=80), clock=clock)

    for _ in range(5):
        run(gw.complete(MESSAGES, CALLER))  # 5 * $0.001 = $0.005
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, Caller(session_id="someone-else-123456", ip="192.0.2.1")))
    assert err.value.reason == "daily_budget_exceeded"
    assert len(llm_calls.calls) == 5

    # Next UTC midnight resets the daily ceiling.
    seconds_to_next_day = 86400 - (clock() % 86400) + 1
    clock.advance(seconds_to_next_day)
    run(gw.complete(MESSAGES, CALLER))
    assert len(llm_calls.calls) == 6


def test_unpriced_model_refuses_to_start_without_explicit_cost_override(monkeypatch):
    unpriced = {"NEXTSTEP_LLM_MODEL": "openai/nonexistent-model-xyz-123"}
    with pytest.raises(ValueError, match="COST_PER_1K_USD"):
        GatewayConfig.from_env(unpriced)
    with pytest.raises(ValueError, match="COST_PER_1K_USD"):
        Gateway(GatewayConfig.from_env(unpriced))

    # Lifespan startup in main.py builds Gateway from env and fails at boot, not on a request.
    from nextstep_api.main import app

    monkeypatch.setenv("NEXTSTEP_LLM_MODEL", "openai/nonexistent-model-xyz-123")
    monkeypatch.delenv("NEXTSTEP_LLM_INPUT_COST_PER_1K_USD", raising=False)
    monkeypatch.delenv("NEXTSTEP_LLM_OUTPUT_COST_PER_1K_USD", raising=False)
    with pytest.raises(ValueError, match="COST_PER_1K_USD"):
        with TestClient(app):
            pass

    # With both overrides set, the same unpriced model boots cleanly.
    monkeypatch.setenv("NEXTSTEP_LLM_INPUT_COST_PER_1K_USD", "0.015")
    monkeypatch.setenv("NEXTSTEP_LLM_OUTPUT_COST_PER_1K_USD", "0.03")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize(
    "bad_config",
    [
        {"input_cost_per_1k_usd": 0.015},  # only half of the override set
        {"output_cost_per_1k_usd": 0.015},
        {"input_cost_per_1k_usd": 0.0, "output_cost_per_1k_usd": 0.015},
        {"input_cost_per_1k_usd": -1, "output_cost_per_1k_usd": 0.015},
        {"input_cost_per_1k_usd": 0.015, "output_cost_per_1k_usd": float("nan")},
        {"input_cost_per_1k_usd": 0.015, "output_cost_per_1k_usd": float("inf")},
    ],
)
def test_cost_override_must_be_complete_positive_and_finite(bad_config):
    with pytest.raises(ValueError):
        GatewayConfig(
            model="openai/nonexistent-model-xyz-123",
            **bad_config,
        )


def test_unpriced_model_with_cost_override_enforces_real_usd_price(llm_calls, monkeypatch):
    def no_litellm_price(*args, **kwargs):
        raise RuntimeError("model not in LiteLLM price map")

    # LiteLLM cannot price this model at all: the override is the ONLY price source.
    monkeypatch.setattr(gateway_module.litellm, "cost_per_token", no_litellm_price)
    monkeypatch.setattr(gateway_module.litellm, "completion_cost", no_litellm_price)
    monkeypatch.setattr(gateway_module.litellm, "token_counter", lambda *, model, messages: 1000)

    # $15 / $30 per 1M tokens = $0.015 / $0.03 per 1K tokens (Dailker's $15/M case).
    config = GatewayConfig(
        model="custom/$15-per-million-model",
        input_cost_per_1k_usd=0.015,
        output_cost_per_1k_usd=0.03,
        max_tokens_per_call=1000,
        daily_budget_usd=0.06,
    )
    gw = Gateway(config)

    # One reservation is 1000*0.015 + 1000*0.03 = $0.045 (never 1e-6/token = $0.002).
    # Actual usage is mocked at 50 prompt + 25 completion -> $0.0015 reconciled.
    first = run(gw.complete(MESSAGES, CALLER))
    assert first.cost_usd == pytest.approx(0.0015)

    # Unmetered response keeps the $0.045 reservation; 3rd unmetered call would need
    # $0.0015 + $0.045 + $0.045 > $0.06, whereas the bogus floor would have allowed it.
    async def unmetered(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage=None,
            model="m",
        )

    monkeypatch.setattr(gateway_module.litellm, "acompletion", unmetered)
    run(gw.complete(MESSAGES, Caller(session_id="session-unmetered-2", ip="198.51.100.2")))
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, Caller(session_id="session-unmetered-3", ip="198.51.100.3")))
    assert err.value.reason == "daily_budget_exceeded"


def test_cost_override_applies_to_priced_model_too(llm_calls):
    gw = Gateway(GatewayConfig(input_cost_per_1k_usd=1.0, output_cost_per_1k_usd=2.0))
    result = run(gw.complete(MESSAGES, CALLER))
    # 50 * 1.0 / 1000 + 25 * 2.0 / 1000 = $0.10, ignoring the fake price map's $0.001.
    assert result.cost_usd == pytest.approx(0.1)


# Failures, secret hygiene and concurrency.


def test_failed_call_releases_tokens_and_spend_but_keeps_request_count(llm_calls, caplog):
    secret = "sk-supersecret-000111"
    prompt_secret = "family-income-45000-and-grades"
    prompt = [{"role": "user", "content": prompt_secret}]
    llm_calls.behaviour["fail_with"] = RuntimeError(
        f"401 invalid key {secret} while handling {prompt_secret}"
    )
    gw = Gateway(
        GatewayConfig(
            api_key=secret,
            session_requests_per_window=3,
            max_tokens_per_call=80,  # one reservation is 50 + 80 = 130 tokens
            session_tokens_per_window=200,  # one reservation fits, two live ones wouldn't
            ip_tokens_per_window=1000,
            daily_budget_usd=0.01,
        )
    )

    with caplog.at_level("WARNING"):
        for _ in range(3):
            with pytest.raises(GatewayUnavailable) as err:
                run(gw.complete(prompt, CALLER))
            assert secret not in str(err.value)
            assert prompt_secret not in str(err.value)

    # A 4th attempt is refused by the request limit even though every call failed: retries are
    # bounded, and the token/spend reservations from failed calls were all refunded.
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(prompt, CALLER))
    assert err.value.reason == "session_request_limit"
    assert sum(gw._daily_spend.values()) == pytest.approx(0.0)
    assert gw._events[f"s:{CALLER.session_id}"][0].tokens == 0
    assert len(llm_calls.calls) == 3  # 3 provider attempts; the 4th never left the gateway

    logs = caplog.text
    assert secret not in logs
    assert prompt_secret not in logs
    assert "RuntimeError" in logs
    assert "sk-supersecret" not in repr(gw.config)
    assert gateway_module.litellm.telemetry is False


def test_concurrent_calls_cannot_overspend_daily_budget(llm_calls, monkeypatch):
    # Each reservation is $0.0021, actual cost $0.001; budget $0.0065 allows 3 in flight at once
    # ($0.0063 <= $0.0065, and the 4th would make $0.0084). Tasks 4-10 run their reservation
    # check before the first three finish their 0.01s fake call.
    async def slow_acompletion(**kwargs):
        await asyncio.sleep(0.01)
        return fake_response()

    monkeypatch.setattr(gateway_module.litellm, "acompletion", slow_acompletion)
    gw = Gateway(GatewayConfig(daily_budget_usd=0.0065, max_tokens_per_call=80))

    async def gather():
        return await asyncio.gather(
            *(
                gw.complete(MESSAGES, Caller(session_id=f"s-{i:020d}", ip=f"10.0.0.{i}"))
                for i in range(10)
            ),
            return_exceptions=True,
        )

    results = run(gather())
    succeeded = [r for r in results if isinstance(r, gateway_module.GatewayResult)]
    limited = [r for r in results if isinstance(r, GatewayLimitExceeded)]
    assert len(succeeded) == 3
    assert len(limited) == 7
    assert all(r.reason == "daily_budget_exceeded" for r in limited)
    assert sum(gw._daily_spend.values()) == pytest.approx(0.003)


def test_config_from_env_validates_and_keeps_key_out_of_repr():
    config = GatewayConfig.from_env(
        {
            "NEXTSTEP_LLM_MODEL": "openai/gpt-4o-mini",
            "NEXTSTEP_LLM_API_KEY": "sk-env-secret-xyz",
            "NEXTSTEP_LLM_MAX_TOKENS": "400",
            "NEXTSTEP_LLM_DAILY_BUDGET_USD": "2.5",
            "NEXTSTEP_LLM_SESSION_REQUESTS": "12",
            "NEXTSTEP_LLM_INPUT_COST_PER_1K_USD": "0.02",
            "NEXTSTEP_LLM_OUTPUT_COST_PER_1K_USD": "0.06",
        }
    )
    assert config.model == "openai/gpt-4o-mini"
    assert config.max_tokens_per_call == 400
    assert config.daily_budget_usd == 2.5
    assert config.session_requests_per_window == 12
    assert config.input_cost_per_1k_usd == 0.02
    assert config.output_cost_per_1k_usd == 0.06
    assert config.api_key == "sk-env-secret-xyz"
    assert "sk-env-secret-xyz" not in repr(config)

    for bad_env in (
        {"NEXTSTEP_LLM_MODEL": "  "},
        {"NEXTSTEP_LLM_MAX_TOKENS": "not-a-number"},
        {"NEXTSTEP_LLM_MAX_TOKENS": "0"},
        {"NEXTSTEP_LLM_DAILY_BUDGET_USD": "-1"},
        {"NEXTSTEP_LLM_TIMEOUT_SECONDS": "nan"},
        {"NEXTSTEP_LLM_INPUT_COST_PER_1K_USD": "not-a-number"},
    ):
        with pytest.raises(ValueError):
            GatewayConfig.from_env(bad_env)


# FastAPI dependencies and HTTP error mapping (wiring used by #15 and profile extraction).


def make_app(gw: Gateway) -> FastAPI:
    app = FastAPI()
    add_gateway_exception_handlers(app)
    app.state.llm_gateway = gw

    @app.post("/test-call")
    async def test_call(caller: gateway_module.CallerDep, gateway_dep: gateway_module.GatewayDep):
        result = await gateway_dep.complete(MESSAGES, caller)
        return {"text": result.text, "caller_ip": caller.ip}

    return app


def make_client(gw: Gateway) -> TestClient:
    return TestClient(make_app(gw), client=("203.0.113.99", 1234))


def test_http_caller_requires_valid_session_header_and_ignores_x_forwarded_for(llm_calls):
    gw = Gateway(GatewayConfig())
    client = make_client(gw)
    session_id = "3f6b9c1e-2a4d-4e8f-9b1c-0123456789ab"

    assert client.post("/test-call").status_code == 422
    assert client.post("/test-call", headers={"X-Session-Id": "short"}).status_code == 422
    assert llm_calls.calls == []  # rejected before touching the gateway

    response = client.post(
        "/test-call",
        headers={"X-Session-Id": session_id, "X-Forwarded-For": "1.2.3.4"},
    )
    assert response.status_code == 200
    assert response.json()["caller_ip"] == "203.0.113.99"  # real peer, not spoofable header


def _serve_in_thread(asgi_app, *, proxy_headers: bool):
    """Run a real uvicorn server on 127.0.0.1 (an IP in uvicorn's default trusted set)."""
    import contextlib
    import http.client
    import socket
    import threading
    import time

    import uvicorn

    @contextlib.contextmanager
    def server_cm():
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        port = sock.getsockname()[1]
        config = uvicorn.Config(
            app=asgi_app,
            host="127.0.0.1",
            port=port,
            proxy_headers=proxy_headers,
            forwarded_allow_ips="127.0.0.1",
            log_level="error",
            access_log=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=lambda: asyncio.run(server.serve(sockets=[sock])), daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("uvicorn test server did not start")
                time.sleep(0.01)
            yield port
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            sock.close()

    def post(port: int, session_id: str, xff: str | None) -> tuple[int, dict]:
        import json

        headers = {"X-Session-Id": session_id}
        if xff is not None:
            headers["X-Forwarded-For"] = xff
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/test-call", body=b"{}", headers=headers)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read())
        finally:
            conn.close()

    return server_cm, post


def test_uvicorn_proxy_headers_from_trusted_peer_rewrites_ip_unless_disabled(llm_calls):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    session_id = "3f6b9c1e-2a4d-4e8f-9b1c-0123456789ab"

    # 1) Through uvicorn's ProxyHeadersMiddleware from a trusted peer (127.0.0.1), XFF wins.
    # This is uvicorn's default `proxy_headers=True` setup and shows why TestClient on a
    # non-trusted IP hid the problem: the middleware rewrites client BEFORE get_caller runs.
    wrapped = ProxyHeadersMiddleware(make_app(Gateway(GatewayConfig())), trusted_hosts="127.0.0.1")
    proxied_client = TestClient(wrapped, client=("127.0.0.1", 1234))
    resp = proxied_client.post(
        "/test-call",
        headers={"X-Session-Id": session_id, "X-Forwarded-For": "198.51.100.7"},
    )
    assert resp.status_code == 200
    assert resp.json()["caller_ip"] == "198.51.100.7"

    # 2) Same trusted local peer, real uvicorn server with proxy_headers=False (the documented
    # `--no-proxy-headers` start command): XFF from any caller is ignored, and rotating XFF
    # cannot mint fresh IP budgets — the shared 127.0.0.1 budget is what gets used.
    gw = Gateway(GatewayConfig(session_requests_per_window=100, ip_requests_per_window=3))
    server_cm, post = _serve_in_thread(make_app(gw), proxy_headers=False)
    with server_cm() as port:
        for i, fake_ip in enumerate(["198.51.100.1", "198.51.100.2", "198.51.100.3"]):
            status, body = post(port, f"session-trusted-{i:016d}", fake_ip)
            assert status == 200
            assert body["caller_ip"] == "127.0.0.1"
        # 4th new session from rotating XFF still hits the 127.0.0.1 IP limit.
        status, body = post(port, "session-trusted-999999999999", "198.51.100.4")
        assert status == 429
        assert body["detail"]["error"] == "ip_request_limit"

    # 3) Control: the exact same client requests against real uvicorn with proxy_headers=True
    # (uvicorn's default) DO spoof a new IP on every call — confirming `--no-proxy-headers` and
    # the `--no-proxy-headers` README command are what close the hole.
    default_gw = Gateway(GatewayConfig(session_requests_per_window=100, ip_requests_per_window=3))
    server_cm, post = _serve_in_thread(make_app(default_gw), proxy_headers=True)
    with server_cm() as port:
        for i, fake_ip in enumerate(
            ["198.51.100.1", "198.51.100.2", "198.51.100.3", "198.51.100.4"]
        ):
            status, body = post(port, f"session-default-{i:017d}", fake_ip)
            assert status == 200
            assert body["caller_ip"] == fake_ip


def test_http_errors_are_429_with_retry_after_and_503_without_secrets(llm_calls):
    session_headers = {"X-Session-Id": "3f6b9c1e-2a4d-4e8f-9b1c-0123456789ab"}
    limited_client = make_client(
        Gateway(GatewayConfig(session_requests_per_window=1, ip_requests_per_window=10))
    )
    assert limited_client.post("/test-call", headers=session_headers).status_code == 200
    refused = limited_client.post("/test-call", headers=session_headers)
    assert refused.status_code == 429
    assert refused.json()["detail"]["error"] == "session_request_limit"
    assert int(refused.headers["retry-after"]) == refused.json()["detail"]["retry_after_seconds"]

    secret = "sk-leak-check-999888"
    llm_calls.behaviour["fail_with"] = RuntimeError(f"bad key {secret}")
    failed_client = make_client(Gateway(GatewayConfig(api_key=secret)))
    failed = failed_client.post("/test-call", headers=session_headers)
    assert failed.status_code == 503
    assert failed.json()["detail"]["error"] == "model_unavailable"
    assert secret not in failed.text


# Follow-up from Mike's review: unmetered usage, IPv6 /64, input cap, startup check.


@pytest.mark.parametrize("usage_kind", ["none", "zero_tokens"])
def test_missing_or_zero_usage_keeps_reservation_and_hits_budget(
    llm_calls, monkeypatch, usage_kind
):
    async def unmetered(**kwargs):
        llm_calls.calls.append(kwargs)
        if usage_kind == "none":
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
                usage=None,
                model="m",
            )
        return fake_response(prompt=0, completion=0)

    monkeypatch.setattr(gateway_module.litellm, "acompletion", unmetered)
    # Default max_tokens (800) + 50 estimated prompt tokens reserve $0.0165 per call.
    # With a $0.05 daily budget only 3 such calls fit ($0.0495); a 4th must be refused.
    gw = Gateway(GatewayConfig(daily_budget_usd=0.05))

    for _ in range(3):
        result = run(gw.complete(MESSAGES, CALLER))
        assert result.cost_usd == pytest.approx(0.0165)
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, CALLER))
    assert err.value.reason == "daily_budget_exceeded"
    assert len(llm_calls.calls) == 3
    assert sum(gw._daily_spend.values()) == pytest.approx(0.0495)
    assert gw._events[f"s:{CALLER.session_id}"][0].tokens == 850  # reservation kept, not 0


def test_ipv6_limits_are_keyed_by_slash_64(llm_calls):
    gw = Gateway(GatewayConfig(session_requests_per_window=50, ip_requests_per_window=3))

    for i, addr in enumerate(["2001:db8:1:2::1", "2001:db8:1:2::2", "2001:db8:1:2::3"]):
        run(gw.complete(MESSAGES, Caller(session_id=f"session-{i:024d}", ip=addr)))
    # 4th address inside the same /64: refused by the IP limit.
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, Caller(session_id="session-ipv6-4th", ip="2001:db8:1:2::14")))
    assert err.value.reason == "ip_request_limit"
    assert len(llm_calls.calls) == 3

    # A different /64 is unaffected.
    run(gw.complete(MESSAGES, Caller(session_id="session-ipv6-5th", ip="2001:db8:1:3::1")))
    assert len(llm_calls.calls) == 4


def test_ipv4_mapped_ipv6_shares_the_ipv4_limit(llm_calls):
    gw = Gateway(GatewayConfig(session_requests_per_window=50, ip_requests_per_window=2))

    run(gw.complete(MESSAGES, Caller(session_id="session-mapped-1", ip="::ffff:203.0.113.10")))
    run(gw.complete(MESSAGES, Caller(session_id="session-plain-1", ip="203.0.113.10")))
    with pytest.raises(GatewayLimitExceeded) as err:
        run(gw.complete(MESSAGES, Caller(session_id="session-mapped-2", ip="::ffff:203.0.113.10")))
    assert err.value.reason == "ip_request_limit"
    assert len(llm_calls.calls) == 2


def test_max_input_tokens_refuses_before_reserving_or_calling(llm_calls, monkeypatch):
    gw = Gateway(GatewayConfig(max_input_tokens=100))
    monkeypatch.setattr(gateway_module.litellm, "token_counter", lambda *, model, messages: 101)

    with pytest.raises(gateway_module.GatewayInputTooLarge) as err:
        run(gw.complete(MESSAGES, CALLER))
    assert err.value.max_input_tokens == 100
    assert llm_calls.calls == []
    assert gw._daily_spend == {} and gw._events == {}

    monkeypatch.setattr(gateway_module.litellm, "token_counter", lambda *, model, messages: 100)
    run(gw.complete(MESSAGES, CALLER))  # exactly at the limit is allowed
    assert len(llm_calls.calls) == 1


def test_http_oversized_input_gets_413(llm_calls, monkeypatch):
    client = make_client(Gateway(GatewayConfig(max_input_tokens=60)))
    monkeypatch.setattr(gateway_module.litellm, "token_counter", lambda *, model, messages: 61)
    response = client.post(
        "/test-call", headers={"X-Session-Id": "3f6b9c1e-2a4d-4e8f-9b1c-0123456789ab"}
    )
    assert response.status_code == 413
    assert response.json()["detail"]["error"] == "input_too_large"
    assert response.json()["detail"]["max_input_tokens"] == 60
    assert llm_calls.calls == []


def test_startup_builds_gateway_in_lifespan_and_fails_fast_on_bad_env(monkeypatch):
    from nextstep_api.main import app

    monkeypatch.delenv("NEXTSTEP_LLM_MAX_INPUT_TOKENS", raising=False)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert isinstance(app.state.llm_gateway, Gateway)

    monkeypatch.setenv("NEXTSTEP_LLM_MAX_INPUT_TOKENS", "0")
    with pytest.raises(ValueError):
        with TestClient(app):
            pass


def test_litellm_version_floor_excludes_compromised_releases():
    import tomllib
    from pathlib import Path

    pyproject = tomllib.loads(Path("pyproject.toml").read_text())
    specs = pyproject["project"]["dependencies"]
    assert "litellm>=1.115.1" in specs
