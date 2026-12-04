"""Pruebas del cliente multi-proveedor. No llaman a ninguna API."""

import anthropic
import httpx2
import pytest
from google.genai import errors as genai_errors

from src.config import Params, cost_usd
from src.llm_client import CircuitBreaker, LLMClient, backoff_delay, call_with_retries
from src.providers import MockProvider, ProviderAPIError, ToolSpec, anthropic_error, gemini_error
from src.schema import ConfigError, ProviderError, TriageResponse, tool_schema

TOOL = ToolSpec("registrar_triage", "Registra el triage.", tool_schema())
PARAMS = Params()


def no_sleep(_seconds):
    pass


def test_mock_returns_arguments_that_meet_the_contract():
    response = MockProvider().call("reglas", "me cobraron dos veces", TOOL)
    assert TriageResponse.model_validate(response.args).category == "billing"


def test_backoff_doubles_and_is_capped():
    delays = [backoff_delay(n, None, PARAMS, jitter=0.0) for n in (1, 2, 3, 20)]
    assert delays == [1.0, 2.0, 4.0, PARAMS.backoff_cap_s]


def test_backoff_respects_the_delay_suggested_by_the_server():
    assert backoff_delay(1, 7.0, PARAMS, jitter=0.5) == 7.5


def test_rate_limit_is_retried_until_success():
    waits = []
    provider = MockProvider(["rate_limit", "server_error", "ok"])
    response = call_with_retries(provider, "r", "hola", TOOL, PARAMS, waits.append)
    assert response.args is not None and len(provider.calls) == 3 and len(waits) == 2


def test_retries_have_a_limit():
    provider = MockProvider(["server_error"])
    with pytest.raises(ProviderAPIError):
        call_with_retries(provider, "r", "hola", TOOL, PARAMS, no_sleep)
    assert len(provider.calls) == PARAMS.max_api_attempts


def test_authentication_errors_are_not_retried():
    provider = MockProvider(["auth_error"])
    with pytest.raises(ProviderAPIError):
        call_with_retries(provider, "r", "hola", TOOL, PARAMS, no_sleep)
    assert len(provider.calls) == 1


def test_fallback_answers_when_the_primary_is_unavailable():
    primary, secondary = MockProvider(["server_error"]), MockProvider()
    client = LLMClient("gemini", providers={"gemini": primary, "anthropic": secondary}, sleep=no_sleep)
    assert client.ask("r", "hola", TOOL).args is not None
    assert len(secondary.calls) == 1


def test_without_fallback_the_failure_is_reported():
    client = LLMClient("gemini", fallback=False, providers={"gemini": MockProvider(["auth_error"])}, sleep=no_sleep)
    with pytest.raises(ProviderError):
        client.ask("r", "hola", TOOL)


def test_bad_request_does_not_fall_back():
    class BadRequest(MockProvider):
        def call(self, system, user, tool):
            raise ProviderAPIError("400", provider="gemini", status=400)

    secondary = MockProvider()
    client = LLMClient("gemini", providers={"gemini": BadRequest(), "anthropic": secondary}, sleep=no_sleep)
    with pytest.raises(ProviderError):
        client.ask("r", "hola", TOOL)
    assert secondary.calls == []


def test_circuit_breaker_opens_and_allows_a_probe_after_the_cooldown():
    now = [0.0]
    breaker = CircuitBreaker(threshold=2, cooldown_s=10, clock=lambda: now[0])
    breaker.record_failure()
    assert breaker.allow()
    breaker.record_failure()
    assert not breaker.allow()
    now[0] = 11.0
    assert breaker.allow()
    breaker.record_success()
    assert breaker.failures == 0


def test_anthropic_rate_limit_is_normalized():
    request = httpx2.Request("POST", "https://example.invalid")
    response = httpx2.Response(429, headers={"retry-after": "7"}, request=request)
    error = anthropic_error(anthropic.RateLimitError("slow down", response=response, body=None))
    assert error.retryable and error.status == 429 and error.retry_after == 7.0


def test_gemini_rate_limit_is_normalized():
    body = {"error": {"message": "quota", "details": [{"@type": "x/google.rpc.RetryInfo", "retryDelay": "37s"}]}}
    error = gemini_error(genai_errors.ClientError(429, body))
    assert error.retryable and error.retry_after == 37.0


def test_cost_is_reproducible_from_the_price_list():
    assert cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert cost_usd("gemini-3.1-flash-lite", 1000, 200) == pytest.approx(0.00055)


def test_unknown_model_has_no_silent_price():
    with pytest.raises(ConfigError):
        cost_usd("modelo-sin-precio", 1, 1)
