"""Proveedores de LLM con una misma interfaz: `call(system, user, tool) -> LLMResponse`.

Cada uno traduce las diferencias de su SDK (formato de la herramienta, nombres del uso de
tokens y errores) a los mismos tipos. Los SDK quedan sin reintentos propios: la política de
reintentos vive en un solo lugar, `llm_client`.
"""

import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic
import httpx2
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from src.config import Params, cost_usd, model_for


@dataclass(frozen=True)
class ToolSpec:
    """La función que el modelo está obligado a "llamar"; su esquema es el contrato."""

    name: str
    description: str
    schema: dict[str, Any]


@dataclass
class LLMResponse:
    args: dict | None  # argumentos de la herramienta; None si no la llamó
    raw: str  # lo que vino, para poder explicar un error
    input_tokens: int
    output_tokens: int  # incluye razonamiento interno, que también se cobra
    latency_s: float
    cost_usd: float
    model: str
    provider: str
    stop_reason: str = ""
    refused: bool = False  # el proveedor cortó la respuesta por sus políticas


class ProviderAPIError(Exception):
    """Falla de una llamada, normalizada entre proveedores."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.provider = provider
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after


class Provider(Protocol):
    name: str
    model: str

    def call(self, system: str, user: str, tool: ToolSpec) -> LLMResponse: ...


def is_retryable(status: int) -> bool:
    return status == 429 or status >= 500


def _require_key(variable: str, provider: str) -> str:
    value = os.getenv(variable, "").strip()
    if not value:
        raise ProviderAPIError(f"Falta la variable {variable} (ver .env.example).", provider=provider, status=401)
    return value


# ---------- Gemini ----------

_GEMINI_REFUSALS = ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION")


def _gemini_retry_delay(details: Any) -> float | None:
    """Gemini sugiere la espera en el cuerpo del error (RetryInfo.retryDelay = "37s")."""
    try:
        for item in details["error"]["details"]:
            if item.get("@type", "").endswith("RetryInfo"):
                return float(item["retryDelay"].rstrip("s"))
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    return None


def gemini_error(error: genai_errors.APIError) -> ProviderAPIError:
    return ProviderAPIError(
        f"Gemini {error.code}: {error.message}",
        provider="gemini",
        status=error.code,
        retryable=is_retryable(error.code),
        retry_after=_gemini_retry_delay(error.details),
    )


class GeminiProvider:
    name = "gemini"

    def __init__(self, params: Params, model: str | None = None, client: Any = None):
        self.params = params
        self.model = model or model_for(self.name)
        self.client = client or genai.Client(
            api_key=_require_key("GEMINI_API_KEY", self.name),
            http_options=types.HttpOptions(timeout=int(params.timeout_s * 1000)),
        )

    def _config(self, system: str, tool: ToolSpec) -> types.GenerateContentConfig:
        thinking = types.ThinkingConfig(thinking_level="minimal") if self.model.startswith("gemini-3") else None
        declaration = types.FunctionDeclaration(
            name=tool.name, description=tool.description, parameters_json_schema=tool.schema
        )
        return types.GenerateContentConfig(
            system_instruction=system,
            temperature=self.params.temperature,
            max_output_tokens=self.params.max_tokens,
            tools=[types.Tool(function_declarations=[declaration])],
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="ANY", allowed_function_names=[tool.name])
            ),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=thinking,
        )

    def call(self, system: str, user: str, tool: ToolSpec) -> LLMResponse:
        start = time.perf_counter()
        try:
            response = self.client.models.generate_content(
                model=self.model, contents=user, config=self._config(system, tool)
            )
        except genai_errors.APIError as error:
            raise gemini_error(error) from error
        except (httpx2.HTTPError, ConnectionError, TimeoutError) as error:
            raise ProviderAPIError(
                f"Gemini sin respuesta: {type(error).__name__}", provider=self.name, retryable=True
            ) from error
        latency = time.perf_counter() - start

        usage = response.usage_metadata
        input_tokens = usage.prompt_token_count or 0
        output_tokens = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        candidate = response.candidates[0] if response.candidates else None
        stop = candidate.finish_reason.name if candidate and candidate.finish_reason else ""
        blocked = getattr(getattr(response, "prompt_feedback", None), "block_reason", None)
        refused = bool(blocked) or stop in _GEMINI_REFUSALS
        calls = [] if refused else response.function_calls or []
        if calls:
            args = dict(calls[0].args or {})
            raw = json.dumps(args, ensure_ascii=False, default=str)
        else:
            parts = candidate.content.parts if candidate and candidate.content else None
            args, raw = None, " ".join(part.text or "" for part in parts or [])
        return LLMResponse(
            args, raw, input_tokens, output_tokens, latency,
            cost_usd(self.model, input_tokens, output_tokens), self.model, self.name, stop, refused,
        )


# ---------- Claude ----------


def anthropic_error(error: anthropic.APIError) -> ProviderAPIError:
    if isinstance(error, anthropic.APIStatusError):
        try:
            retry_after = float(error.response.headers.get("retry-after"))
        except (TypeError, ValueError):
            retry_after = None
        return ProviderAPIError(
            f"Claude {error.status_code}: {error.message}",
            provider="anthropic",
            status=error.status_code,
            retryable=is_retryable(error.status_code),
            retry_after=retry_after,
        )
    # sin código HTTP: error de red o tiempo de espera
    return ProviderAPIError(f"Claude sin respuesta: {type(error).__name__}", provider="anthropic", retryable=True)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, params: Params, model: str | None = None, client: Any = None):
        self.params = params
        self.model = model or model_for(self.name)
        self.client = client or anthropic.Anthropic(
            api_key=_require_key("ANTHROPIC_API_KEY", self.name), max_retries=0, timeout=params.timeout_s
        )

    def call(self, system: str, user: str, tool: ToolSpec) -> LLMResponse:
        start = time.perf_counter()
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.params.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                tools=[{"name": tool.name, "description": tool.description, "input_schema": tool.schema}],
                tool_choice={"type": "tool", "name": tool.name},
                output_config={"effort": "low"},
            )
        except anthropic.APIError as error:
            raise anthropic_error(error) from error
        latency = time.perf_counter() - start

        usage = response.usage
        input_tokens = usage.input_tokens
        output_tokens = usage.output_tokens
        refused = response.stop_reason == "refusal"
        # se leen los bloques por tipo: la respuesta puede traer otros antes de la herramienta.
        # Ante un rechazo se descarta todo, aunque haya llegado una llamada a medias.
        args = None if refused else next(
            (dict(block.input) for block in response.content if block.type == "tool_use"), None
        )
        if refused:
            category = getattr(response.stop_details, "category", None)
            raw = f"rechazo del proveedor (categoría: {category})"
        elif args is not None:
            raw = json.dumps(args, ensure_ascii=False, default=str)
        else:
            raw = " ".join(block.text for block in response.content if block.type == "text")
        return LLMResponse(
            args, raw, input_tokens, output_tokens, latency,
            cost_usd(self.model, input_tokens, output_tokens), self.model, self.name, response.stop_reason or "",
            refused,
        )


# ---------- Mock ----------

_MOCK_RULES = (
    ("billing", ("cobr", "factur", "reembols", "reintegr", "cargo"), "review_charge"),
    ("technical", ("error", "caíd", "caid", "lent", "integraci", "falla"), "open_technical_incident"),
    ("account", ("usuario", "contraseña", "acceso", "permiso", "cuenta"), "reset_access"),
)


def _mock_arguments(user: str) -> dict:
    text = user.lower()
    category, action = "other", "escalate_to_agent"
    for name, words, suggested in _MOCK_RULES:
        if any(word in text for word in words):
            category, action = name, suggested
            break
    return {"answer": "Respuesta simulada (mock).", "confidence": 0.5, "category": category, "actions": [action]}


class MockProvider:
    """Proveedor determinista para desarrollar y probar sin costo. No mide calidad.

    `scenarios` define qué pasa en cada llamada sucesiva; el último se repite.
    """

    name = "mock"
    model = "mock"
    SCENARIOS = (
        "ok", "truncated_json", "invalid_category", "no_tool", "refusal", "rate_limit", "server_error", "auth_error"
    )

    def __init__(self, scenarios: Sequence[str] = ("ok",)):
        unknown = set(scenarios) - set(self.SCENARIOS)
        if unknown or not scenarios:
            raise ValueError(f"Escenarios de mock no válidos: {sorted(unknown)}")
        self.scenarios = list(scenarios)
        self.calls: list[tuple[str, str]] = []
        self.moderation_calls: list[tuple[str, str]] = []

    def call(self, system: str, user: str, tool: ToolSpec) -> LLMResponse:
        if "prompt_injection" in tool.schema.get("properties", {}):
            # el moderador simulado no marca nada y no consume escenarios
            self.moderation_calls.append((system, user))
            scores = dict.fromkeys(tool.schema["properties"], 0.0)
            return LLMResponse(scores, json.dumps(scores), len(system) // 4, 10, 0.0, 0.0, self.model, self.name, "mock")
        scenario = self.scenarios[min(len(self.calls), len(self.scenarios) - 1)]
        self.calls.append((system, user))
        if scenario == "rate_limit":
            raise ProviderAPIError("mock 429", provider=self.name, status=429, retryable=True, retry_after=0.0)
        if scenario == "server_error":
            raise ProviderAPIError("mock 503", provider=self.name, status=503, retryable=True)
        if scenario == "auth_error":
            raise ProviderAPIError("mock 401", provider=self.name, status=401)

        args: dict | None = _mock_arguments(user)
        if "reasoning" in tool.schema.get("properties", {}):
            args = {"reasoning": "Razonamiento simulado.", **args}
        if scenario == "invalid_category":
            args = {**args, "category": "factura"}
        raw = json.dumps(args, ensure_ascii=False)
        if scenario == "truncated_json":
            args, raw = None, raw[: len(raw) // 2]
        elif scenario == "no_tool":
            args, raw = None, "Claro, te ayudo con tu consulta."
        refused = scenario == "refusal"
        if refused:
            args, raw = None, "rechazo del proveedor (mock)"
        input_tokens, output_tokens = (len(system) + len(user)) // 4, len(raw) // 4
        return LLMResponse(args, raw, input_tokens, output_tokens, 0.0, 0.0, self.model, self.name, "mock", refused)


def build_provider(name: str, params: Params) -> Provider:
    if name == "gemini":
        return GeminiProvider(params)
    if name == "anthropic":
        return AnthropicProvider(params)
    if name == "mock":
        return MockProvider()
    raise ProviderAPIError(f"Proveedor desconocido: {name}", provider=name)
