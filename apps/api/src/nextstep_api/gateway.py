"""One path for every model call: LiteLLM, with limits and cost guardrails (#10, ADR 0002).

Only the profile conversation, the shortlist explanations and answers call the gateway
(docs/architecture.md, "AI cost and models"). Matching, comparison and checklists are data and
rules and never touch this module.

Rules this module keeps:

- Every model call goes through LiteLLM's `acompletion`. No rotating between free APIs, and no
  silent retries that could multiply spend (`num_retries=0`: one gateway call, one provider call).
- Phase 1 has no accounts, so limits apply per browser session (`X-Session-Id` header) and per IP
  address. Both are checked on every call: the session limit protects one student's usage and the
  IP limit catches someone who rotates session IDs (set higher than the session limit, because
  several students can share one school or home IP). With accounts in phase 2, call sites pass a
  user id in place of the session id and the rest of the gateway doesn't change.
- Cost guardrails bound five things at once: input tokens per call (`max_input_tokens`), output
  tokens per call (`max_tokens` clamped to a ceiling), input + output tokens per window, requests
  per window, and a daily USD spend ceiling on the default model. Tokens and spend are reserved
  before the call and reconciled with real usage afterwards. If a response omits token usage or
  reports zero tokens, its reservation is kept charged — unmetered responses are never free.
  A failed provider call releases its token and spend reservation (the student shouldn't pay for
  our failed call), but keeps its request count so retries can't hammer a failing provider.
- Keys never appear in logs, config reprs or HTTP error bodies. Provider errors can echo a key or
  part of a prompt, so their messages are never passed through: logs get the exception class name
  only, and callers get a fixed, generic message. Prompts and profiles are never logged either.
- `get_caller` reads `request.client.host` and never `X-Forwarded-For` itself, but uvicorn's default
  `proxy_headers=True` trusts 127.0.0.1/::1 (`FORWARDED_ALLOW_IPS`) and rewrites `client` from that
  header BEFORE FastAPI runs. Start the API with `--no-proxy-headers` (as apps/api/README.md does)
  or `request.client.host` is spoofable by any local proxy. When #29 puts a reverse proxy in front,
  use uvicorn's `--forwarded-allow-ips` set to that proxy's address rather than trusting everyone.
  IPv6 callers are keyed by /64 network, since one home or school line gets a whole /64 and
  rotating addresses inside it is trivial; IPv4 callers are keyed by address (IPv4-mapped IPv6
  collapses to IPv4). The daily USD budget is shared by everyone: many IPs or /64s can exhaust it.

In-memory counters are per API process, which is enough for the single-process phase 1 service;
running several API instances later needs a shared store (for example Redis) behind this class.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any

# Use the bundled model price map instead of fetching it from GitHub at import time, so API
# startup (and cost estimates) never depend on raw.githubusercontent.com being reachable.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm
from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse

# Never send prompts or responses to LiteLLM's telemetry endpoint.
litellm.telemetry = False

logger = logging.getLogger(__name__)

Message = dict[str, Any]


class _ConfigError(ValueError):
    """A gateway environment setting is invalid."""


@dataclass(frozen=True)
class GatewayConfig:
    # `repr=False` on api_key so printing or logging the config can never leak the key.
    model: str = "gpt-4o-mini"
    api_key: str | None = field(default=None, repr=False)
    max_tokens_per_call: int = 800
    max_input_tokens: int = 32_000
    timeout_seconds: float = 30.0
    window_seconds: float = 3600.0
    session_requests_per_window: int = 30
    ip_requests_per_window: int = 90
    session_tokens_per_window: int = 120_000
    ip_tokens_per_window: int = 360_000
    daily_budget_usd: float = 5.0
    # Explicit per-1K-token USD pricing for models LiteLLM cannot price (or to override its price).
    input_cost_per_1k_usd: float | None = None
    output_cost_per_1k_usd: float | None = None

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise _ConfigError("model must not be empty")
        positive_ints = {
            "max_tokens_per_call": self.max_tokens_per_call,
            "max_input_tokens": self.max_input_tokens,
            "session_requests_per_window": self.session_requests_per_window,
            "ip_requests_per_window": self.ip_requests_per_window,
            "session_tokens_per_window": self.session_tokens_per_window,
            "ip_tokens_per_window": self.ip_tokens_per_window,
        }
        for name, value in positive_ints.items():
            if isinstance(value, bool) or value <= 0:
                raise _ConfigError(f"{name} must be a positive integer")
        if self.timeout_seconds <= 0 or not math.isfinite(self.timeout_seconds):
            raise _ConfigError("timeout_seconds must be positive and finite")
        if self.window_seconds <= 0 or not math.isfinite(self.window_seconds):
            raise _ConfigError("window_seconds must be positive and finite")
        if self.daily_budget_usd < 0 or not math.isfinite(self.daily_budget_usd):
            raise _ConfigError("daily_budget_usd must be >= 0 and finite")
        self._validate_pricing()

    def _validate_pricing(self) -> None:
        prices = (self.input_cost_per_1k_usd, self.output_cost_per_1k_usd)
        if (prices[0] is None) != (prices[1] is None):
            raise _ConfigError(
                "input_cost_per_1k_usd and output_cost_per_1k_usd must be set together"
            )
        for name, value in zip(
            ("input_cost_per_1k_usd", "output_cost_per_1k_usd"), prices, strict=True
        ):
            if value is not None and (value <= 0 or not math.isfinite(value)):
                raise _ConfigError(f"{name} must be positive and finite")
        if prices[0] is None and not _model_has_price(self.model):
            raise _ConfigError(
                f"model {self.model!r} has no LiteLLM price map entry; set "
                "NEXTSTEP_LLM_INPUT_COST_PER_1K_USD and NEXTSTEP_LLM_OUTPUT_COST_PER_1K_USD"
            )

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> GatewayConfig:
        env = os.environ if environ is None else environ
        defaults = cls()
        model = env.get("NEXTSTEP_LLM_MODEL", defaults.model).strip()
        if not model:
            raise _ConfigError("NEXTSTEP_LLM_MODEL must not be empty")
        return cls(
            model=model,
            api_key=env.get("NEXTSTEP_LLM_API_KEY") or None,
            max_tokens_per_call=_int_env(
                env, "NEXTSTEP_LLM_MAX_TOKENS", defaults.max_tokens_per_call
            ),
            max_input_tokens=_int_env(
                env, "NEXTSTEP_LLM_MAX_INPUT_TOKENS", defaults.max_input_tokens
            ),
            timeout_seconds=_float_env(
                env, "NEXTSTEP_LLM_TIMEOUT_SECONDS", defaults.timeout_seconds
            ),
            window_seconds=_float_env(env, "NEXTSTEP_LLM_WINDOW_SECONDS", defaults.window_seconds),
            session_requests_per_window=_int_env(
                env, "NEXTSTEP_LLM_SESSION_REQUESTS", defaults.session_requests_per_window
            ),
            ip_requests_per_window=_int_env(
                env, "NEXTSTEP_LLM_IP_REQUESTS", defaults.ip_requests_per_window
            ),
            session_tokens_per_window=_int_env(
                env, "NEXTSTEP_LLM_SESSION_TOKENS", defaults.session_tokens_per_window
            ),
            ip_tokens_per_window=_int_env(
                env, "NEXTSTEP_LLM_IP_TOKENS", defaults.ip_tokens_per_window
            ),
            daily_budget_usd=_float_env(
                env, "NEXTSTEP_LLM_DAILY_BUDGET_USD", defaults.daily_budget_usd
            ),
            input_cost_per_1k_usd=_optional_float_env(env, "NEXTSTEP_LLM_INPUT_COST_PER_1K_USD"),
            output_cost_per_1k_usd=_optional_float_env(env, "NEXTSTEP_LLM_OUTPUT_COST_PER_1K_USD"),
        )


def _int_env(env: dict[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise _ConfigError(f"{name} must be an integer") from exc


def _float_env(env: dict[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise _ConfigError(f"{name} must be a number") from exc


def _optional_float_env(env: dict[str, str], name: str) -> float | None:
    raw = env.get(name)
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise _ConfigError(f"{name} must be a number") from exc


def _model_has_price(model: str) -> bool:
    """True only if LiteLLM's local price map lists non-negative token prices for `model`."""
    try:
        info = litellm.get_model_info(model)
        input_price = float(info["input_cost_per_token"])
        output_price = float(info["output_cost_per_token"])
    except Exception:
        return False
    return (
        math.isfinite(input_price)
        and math.isfinite(output_price)
        and input_price >= 0
        and output_price >= 0
    )


@dataclass(frozen=True)
class Caller:
    """Who a gateway call counts against. `session_id` becomes a user id in phase 2."""

    session_id: str
    ip: str


@dataclass(frozen=True)
class GatewayResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class GatewayLimitExceeded(Exception):
    """A caller or budget limit was hit; no model call was made."""

    def __init__(self, reason: str, retry_after_seconds: int) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = max(1, retry_after_seconds)


class GatewayUnavailable(Exception):
    """The model provider failed. Carries no provider error text, key or prompt fragment."""

    def __init__(self) -> None:
        super().__init__("model provider unavailable")


class GatewayInputTooLarge(Exception):
    """Estimated prompt tokens exceed max_input_tokens; no provider call is made."""

    def __init__(self, max_input_tokens: int) -> None:
        super().__init__("input exceeds max_input_tokens")
        self.max_input_tokens = max_input_tokens


@dataclass
class _WindowEvent:
    timestamp: float
    tokens: int


@dataclass
class _Reservation:
    """Held across one in-flight provider call; reconciled once it finishes."""

    event: _WindowEvent
    day: str
    reserved_tokens: int
    reserved_cost: float


def normalize_ip_key(ip: str) -> str:
    """Key for per-IP limits: exact IPv4, /64 prefix for IPv6, IPv4-mapped IPv6 folded to IPv4."""
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return f"raw:{ip}"
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return f"v4:{addr.ipv4_mapped}"
        return f"v6:{ipaddress.ip_network(f'{addr}/64', strict=False)}"
    return f"v4:{addr}"


class Gateway:
    """The only entry point to a model. Calls are safe to make concurrently from async handlers."""

    def __init__(
        self,
        config: GatewayConfig | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config or GatewayConfig.from_env()
        self._clock = clock
        self._lock = asyncio.Lock()
        # Events per window key ("s:<session>" and "i:<ip>"), sharing the same _WindowEvent
        # objects so mutating event.tokens updates both sums. Each request adds one event; on
        # failure its tokens become 0 so it still counts toward request limits. Empty keys are
        # deleted on pruning so unique session IDs can't grow memory without bound.
        self._events: dict[str, list[_WindowEvent]] = {}
        # Spend (actual + in-flight reservations) per UTC day.
        self._daily_spend: dict[str, float] = {}

    async def complete(
        self,
        messages: Sequence[Message],
        caller: Caller,
        *,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> GatewayResult:
        """Make one limited model call; raises GatewayLimitExceeded, GatewayInputTooLarge or
        GatewayUnavailable without exposing provider errors."""
        if not messages:
            raise ValueError("messages must not be empty")
        budget = (
            self.config.max_tokens_per_call
            if max_tokens is None
            else min(max_tokens, self.config.max_tokens_per_call)
        )
        if budget <= 0:
            raise ValueError("max_tokens must be positive")
        prompt_estimate = self._estimate_input_tokens(messages)
        if prompt_estimate > self.config.max_input_tokens:
            raise GatewayInputTooLarge(self.config.max_input_tokens)
        reserved_tokens = prompt_estimate + budget
        # Config validation guarantees a price-map entry or an explicit per-1K override, so
        # reservations always reflect the model's real per-token price.
        reserved_cost = self._cost(prompt_estimate, budget)

        async with self._lock:
            now = self._clock()
            self._prune(now)
            reservation = self._reserve(
                session_key=f"s:{caller.session_id}",
                ip_key=f"i:{normalize_ip_key(caller.ip)}",
                now=now,
                day=self._day(now),
                reserved_tokens=reserved_tokens,
                reserved_cost=reserved_cost,
            )

        kwargs: dict[str, Any] = {
            "model": self.config.model,
            "messages": list(messages),
            "max_tokens": budget,
            "timeout": self.config.timeout_seconds,
            "num_retries": 0,
        }
        if self.config.api_key is not None:
            kwargs["api_key"] = self.config.api_key
        if response_format is not None:
            kwargs["response_format"] = response_format

        try:
            response = await litellm.acompletion(**kwargs)
        except Exception as exc:
            # Never log str(exc): LiteLLM/provider errors can include request headers or prompts.
            logger.warning("LLM call failed with %s", type(exc).__name__)
            async with self._lock:
                self._release(reservation)
            raise GatewayUnavailable() from None

        prompt_tokens, completion_tokens, cost_usd = self._usage_of(response)
        async with self._lock:
            if prompt_tokens + completion_tokens <= 0:
                # Missing or all-zero usage must not overwrite a real reservation with 0:
                # keep the reserved tokens and reserved USD spend charged for this call.
                logger.warning("LLM response reported no token usage; keeping reservation charged")
                self._reconcile(
                    reservation,
                    reservation.reserved_tokens,
                    reservation.reserved_cost,
                )
                cost_usd = reservation.reserved_cost
            else:
                self._reconcile(reservation, prompt_tokens + completion_tokens, cost_usd)
        return GatewayResult(
            text=self._text_of(response),
            model=getattr(response, "model", None) or self.config.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
        )

    @staticmethod
    def _day(now: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(now))

    def _prune(self, now: float) -> None:
        cutoff = now - self.config.window_seconds
        for key in list(self._events):
            kept = [event for event in self._events[key] if event.timestamp > cutoff]
            if kept:
                self._events[key] = kept
            else:
                del self._events[key]
        today = self._day(now)
        self._daily_spend = {
            day: amount for day, amount in self._daily_spend.items() if day == today
        }

    def _reserve(
        self,
        *,
        session_key: str,
        ip_key: str,
        now: float,
        day: str,
        reserved_tokens: int,
        reserved_cost: float,
    ) -> _Reservation:
        session_events = self._events.get(session_key, [])
        ip_events = self._events.get(ip_key, [])
        session_tokens = sum(e.tokens for e in session_events)
        ip_tokens = sum(e.tokens for e in ip_events)
        spent_today = self._daily_spend.get(day, 0.0)

        refusal: tuple[str, float] | None = None
        if len(session_events) >= self.config.session_requests_per_window:
            refusal = ("session_request_limit", self._window_reset_in(session_events, now))
        elif len(ip_events) >= self.config.ip_requests_per_window:
            refusal = ("ip_request_limit", self._window_reset_in(ip_events, now))
        elif session_tokens + reserved_tokens > self.config.session_tokens_per_window:
            refusal = ("session_token_limit", self._window_reset_in(session_events, now))
        elif ip_tokens + reserved_tokens > self.config.ip_tokens_per_window:
            refusal = ("ip_token_limit", self._window_reset_in(ip_events, now))
        elif spent_today + reserved_cost > self.config.daily_budget_usd:
            refusal = ("daily_budget_exceeded", self._seconds_until_next_utc_day(now))

        if refusal is not None:
            reason, retry_after = refusal
            raise GatewayLimitExceeded(reason, math.ceil(retry_after))

        # One shared event object in both lists: updating event.tokens updates both sums.
        event = _WindowEvent(timestamp=now, tokens=reserved_tokens)
        session_events.append(event)
        ip_events.append(event)
        self._events[session_key] = session_events
        self._events[ip_key] = ip_events
        self._daily_spend[day] = spent_today + reserved_cost
        return _Reservation(
            event=event,
            day=day,
            reserved_tokens=reserved_tokens,
            reserved_cost=reserved_cost,
        )

    def _reconcile(self, reservation: _Reservation, actual_tokens: int, actual_cost: float) -> None:
        reservation.event.tokens = actual_tokens
        self._daily_spend[reservation.day] = max(
            0.0,
            self._daily_spend.get(reservation.day, 0.0) + actual_cost - reservation.reserved_cost,
        )

    def _release(self, reservation: _Reservation) -> None:
        # Zero the tokens, keep the event itself so request limits still count failed calls.
        reservation.event.tokens = 0
        self._daily_spend[reservation.day] = max(
            0.0, self._daily_spend.get(reservation.day, 0.0) - reservation.reserved_cost
        )

    def _window_reset_in(self, events: Sequence[_WindowEvent], now: float) -> float:
        oldest = min(e.timestamp for e in events) if events else now
        return max(1.0, (oldest + self.config.window_seconds) - now)

    @staticmethod
    def _seconds_until_next_utc_day(now: float) -> float:
        next_midnight = (int(now // 86400) + 1) * 86400
        return max(1.0, next_midnight - now)

    def _estimate_input_tokens(self, messages: Sequence[Message]) -> int:
        try:
            count = litellm.token_counter(model=self.config.model, messages=list(messages))
            if count > 0:
                return int(count)
        except Exception:
            pass
        # Rough fallback for models LiteLLM has no tokenizer for: never blocks a call on pricing.
        chars = sum(len(str(m.get("content", ""))) for m in messages)
        return chars // 4 + 4 * len(messages)

    def _cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        if self.config.input_cost_per_1k_usd is not None:
            assert self.config.output_cost_per_1k_usd is not None
            return (
                prompt_tokens * self.config.input_cost_per_1k_usd
                + completion_tokens * self.config.output_cost_per_1k_usd
            ) / 1000.0
        try:
            prompt_cost, completion_cost = litellm.cost_per_token(
                model=self.config.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
            cost = float(prompt_cost) + float(completion_cost)
            if cost > 0 or (prompt_tokens == 0 and completion_tokens == 0):
                return max(0.0, cost)
        except Exception:
            pass
        # Fallback to per-token prices from the local price map (also handles $0 local models).
        info = litellm.get_model_info(self.config.model)
        return prompt_tokens * float(info["input_cost_per_token"]) + completion_tokens * float(
            info["output_cost_per_token"]
        )

    def _usage_of(self, response: Any) -> tuple[int, int, float]:
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        if prompt_tokens + completion_tokens <= 0:
            return 0, 0, 0.0
        if self.config.input_cost_per_1k_usd is None:
            try:
                cost = float(litellm.completion_cost(completion_response=response))
                if cost > 0:
                    return prompt_tokens, completion_tokens, cost
            except Exception:
                pass
        return prompt_tokens, completion_tokens, self._cost(prompt_tokens, completion_tokens)

    @staticmethod
    def _text_of(response: Any) -> str:
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError):
            return ""
        return content if isinstance(content, str) else ""


# FastAPI wiring for endpoints that call the gateway ----------------------------

SessionHeader = Annotated[
    str,
    Header(
        alias="X-Session-Id",
        pattern=r"^[A-Za-z0-9_-]{16,64}$",
        description=(
            "Random per-browser-session id generated by the web app (e.g. crypto.randomUUID() "
            "stored in sessionStorage). Not an account; sent only on endpoints that call the model."
        ),
    ),
]


def get_gateway(request: Request) -> Gateway:
    """Shared per-process gateway; tests replace `app.state.llm_gateway` with a test instance."""
    gateway = getattr(request.app.state, "llm_gateway", None)
    if gateway is None:
        gateway = Gateway()
        request.app.state.llm_gateway = gateway
    return gateway


def get_caller(request: Request, session_id: SessionHeader) -> Caller:
    # Safe only when uvicorn runs with --no-proxy-headers (or --forwarded-allow-ips limited to a
    # known proxy): otherwise uvicorn rewrites request.client.host from X-Forwarded-For first.
    ip = request.client.host if request.client is not None else "unknown"
    return Caller(session_id=session_id, ip=ip)


CallerDep = Annotated[Caller, Depends(get_caller)]
GatewayDep = Annotated[Gateway, Depends(get_gateway)]


def add_gateway_exception_handlers(app: FastAPI) -> None:
    """Map gateway errors to safe HTTP responses; call once on the FastAPI app."""

    @app.exception_handler(GatewayLimitExceeded)
    async def _limit_exceeded(_: Request, exc: GatewayLimitExceeded) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={
                "detail": {"error": exc.reason, "retry_after_seconds": exc.retry_after_seconds}
            },
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    @app.exception_handler(GatewayInputTooLarge)
    async def _input_too_large(_request: Request, exc: GatewayInputTooLarge) -> JSONResponse:
        return JSONResponse(
            status_code=413,
            content={
                "detail": {
                    "error": "input_too_large",
                    "max_input_tokens": exc.max_input_tokens,
                    "message": "That message is too long for the free model limit.",
                }
            },
        )

    @app.exception_handler(GatewayUnavailable)
    async def _unavailable(_request: Request, _exc: GatewayUnavailable) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "detail": {
                    "error": "model_unavailable",
                    "message": "The model didn't answer just now. Nothing was computed; try again.",
                }
            },
        )
