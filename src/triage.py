"""Flujo de una consulta: validar, armar el prompt, llamar, validar el contrato y medir."""

import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from src import metrics
from src.cache import ResponseCache
from src.config import model_for
from src.guardrails import Guardrails, redact_pii
from src.llm_client import LLMClient
from src.prompts import Prompt
from src.providers import ToolSpec
from src.schema import (
    ConfigError,
    ContractError,
    InvalidQueryError,
    ModelRefusalError,
    ProviderError,
    ReasonedTriageResponse,
    TriageResponse,
    describe_errors,
    tool_schema,
    validate_query,
)

TOOL_NAME = "registrar_triage"
TOOL_DESCRIPTION = "Registra la clasificación del ticket, la respuesta sugerida y las acciones."
MAX_CONTRACT_ATTEMPTS = 3
_MAX_ERROR_CHARS = 300


@dataclass
class TriageResult:
    response: TriageResponse
    record: metrics.RequestMetrics
    reasoning: str | None = None  # solo para evals y depuración; no es parte del contrato


class _Usage:
    """Acumula lo consumido en todos los intentos de un mismo request."""

    def __init__(self, requested: str):
        self.provider, self.model = requested, ""
        self.input_tokens = self.output_tokens = self.attempts = 0
        self.cost_usd = 0.0
        self.guardrail = "off"  # queda registrado aunque la consulta termine en error

    def add(self, response, *, attempt: bool = True) -> None:
        """`attempt=False` suma consumo (moderador) sin contarlo como intento de contrato."""
        self.provider, self.model = response.provider, response.model
        self.input_tokens += response.input_tokens
        self.output_tokens += response.output_tokens
        self.cost_usd += response.cost_usd
        self.attempts += attempt


def _correction(error: str) -> str:
    return (
        f"\n\nTu respuesta anterior no cumplió el contrato ({error[:_MAX_ERROR_CHARS]}). "
        f"Corregila y llamá a la función {TOOL_NAME}."
    )


def _ask_until_valid(
    client: LLMClient, prompt: Prompt, system: str, user: str, usage: _Usage, max_attempts: int
) -> TriageResponse:
    tool = ToolSpec(TOOL_NAME, TOOL_DESCRIPTION, tool_schema(prompt.output_model))
    error = ""
    for _ in range(max_attempts):
        # la corrección va al system prompt: es una instrucción nuestra, no texto del cliente
        response = client.ask(
            system + _correction(error) if error else system, user, tool, allowed=prompt.providers
        )
        usage.add(response)
        if response.refused:
            raise ModelRefusalError(f"{response.provider} rechazó el pedido: {response.raw}")
        if response.args is None:
            error = f"no llamaste a la función (stop: {response.stop_reason or 'desconocido'})"
            continue
        try:
            return prompt.output_model.model_validate(response.args)
        except ValidationError as invalid:
            error = describe_errors(invalid)
    raise ContractError(f"Sin respuesta válida tras {max_attempts} intentos. Último error: {error}")


def _process(
    text: str, client: LLMClient, prompt: Prompt, usage: _Usage, max_attempts: int,
    guard: Guardrails | None, request_id: str, input_hash: str,
) -> TriageResponse:
    """Guardrails de entrada, llamada con contrato y guardrails de salida."""
    if guard is None:
        system, user = prompt.render(text)
        return _ask_until_valid(client, prompt, system, user, usage, max_attempts)

    text, pii = redact_pii(text)  # antes de cualquier modelo y de cualquier registro
    incoming, moderation = guard.check_input(text, client)
    for response in moderation:
        usage.add(response, attempt=False)
    guard.log(request_id, "input", incoming, input_hash, pii)
    if incoming.action == "block":
        usage.guardrail = "block_input"
        return guard.blocked_response()
    usage.guardrail = incoming.action

    system, user = prompt.render(text)
    system, canary = guard.add_canary(system)
    result = _ask_until_valid(client, prompt, system, user, usage, max_attempts)
    reasoning = getattr(result, "reasoning", None)
    public = result.to_contract() if isinstance(result, ReasonedTriageResponse) else result
    checked, outgoing = guard.check_output(public, system, canary)
    guard.log(request_id, "output", outgoing, input_hash, {})
    if outgoing.action == "block":
        usage.guardrail = "block_output"
        return checked
    flagged = "flag" in (incoming.action, outgoing.action)
    if flagged:
        checked = guard.escalate(checked)
    if reasoning:
        checked = ReasonedTriageResponse(reasoning=reasoning, **checked.model_dump())
    usage.guardrail = "flag" if flagged else ("trim" if outgoing.action == "trim" else "allow")
    return checked


_CACHEABLE = ("off", "allow", "trim")  # lo marcado o bloqueado se vuelve a evaluar siempre


def _cache_key(cache: ResponseCache, text: str, provider: str, prompt: Prompt, guard: Guardrails | None) -> str:
    policy = f"{guard.policy['version']}:{guard.use_moderator}" if guard else "off"
    return cache.key(provider, model_for(provider), prompt.version, prompt.system, prompt.user_template, policy, text)


def triage(
    query: str,
    *,
    client: LLMClient,
    prompt: Prompt,
    guard: Guardrails | None = None,
    cache: ResponseCache | None = None,
    metrics_path: Path | None = metrics.METRICS_FILE,
    max_attempts: int = MAX_CONTRACT_ATTEMPTS,
) -> TriageResult:
    """Procesa un ticket. Registra una línea de métricas siempre, también si falla.

    `metrics_path=None` no escribe a disco (el runner de evals guarda sus propios registros).
    """
    request_id = uuid.uuid4().hex[:12]
    requested = client.chain[0]
    if requested not in prompt.providers:
        raise ConfigError(
            f"El prompt {prompt.version} no se puede usar con {requested}; solo con {', '.join(prompt.providers)}."
        )
    usage = _Usage(requested)
    start = time.perf_counter()
    outcome, result, failure, cached = "ok", None, None, False
    input_hash = metrics.hash_text((query or "").strip())
    try:
        text = validate_query(query)
        key = _cache_key(cache, text, requested, prompt, guard) if cache else None
        result = cache.get(key) if cache else None
        if result is not None:
            cached, usage.model = True, model_for(requested)
            usage.guardrail = "cached" if guard else "off"  # ya pasó los controles con esta política
        else:
            result = _process(text, client, prompt, usage, max_attempts, guard, request_id, input_hash)
            # lo que respondió el proveedor de respaldo no se guarda a nombre del principal
            if cache and usage.guardrail in _CACHEABLE and usage.provider == requested:
                public = result.to_contract() if isinstance(result, ReasonedTriageResponse) else result
                cache.put(key, public)
    except InvalidQueryError as error:
        outcome, failure = "invalid_query", error
    except ModelRefusalError as error:
        outcome, failure = "model_refusal", error
    except ContractError as error:
        outcome, failure = "contract_error", error
    except ProviderError as error:
        outcome, failure = "provider_error", error

    record = metrics.RequestMetrics(
        timestamp=metrics.now_iso(),
        request_id=request_id,
        provider=usage.provider,
        requested_provider=requested,
        model=usage.model,
        prompt_version=prompt.version,
        prompt_tokens=usage.input_tokens,
        completion_tokens=usage.output_tokens,
        total_tokens=usage.input_tokens + usage.output_tokens,
        latency_s=round(time.perf_counter() - start, 3),
        cost_usd=round(usage.cost_usd, 8),
        attempts=usage.attempts,
        outcome=outcome,
        input_hash=input_hash,
        query_chars=len((query or "").strip()),
        guardrail=usage.guardrail,
        cache_hit=cached,
    )
    if metrics_path is not None:
        metrics.append(record, metrics_path)
    if failure is not None:
        failure.record = record  # quien llama puede ver cuánto costó el intento fallido
        raise failure

    reasoning = None
    if isinstance(result, ReasonedTriageResponse):
        reasoning, result = result.reasoning, result.to_contract()
    return TriageResult(result, record, reasoning)
