"""Flujo de una consulta: validar, armar el prompt, llamar, validar el contrato y medir."""

import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from src import metrics
from src.llm_client import LLMClient
from src.prompts import Prompt
from src.providers import ToolSpec
from src.schema import (
    ContractError,
    ConfigError,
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

    def add(self, response) -> None:
        self.provider, self.model = response.provider, response.model
        self.input_tokens += response.input_tokens
        self.output_tokens += response.output_tokens
        self.cost_usd += response.cost_usd
        self.attempts += 1


def _correction(error: str) -> str:
    return (
        f"\n\nTu respuesta anterior no cumplió el contrato ({error[:_MAX_ERROR_CHARS]}). "
        f"Corregila y llamá a la función {TOOL_NAME}."
    )


def _ask_until_valid(
    client: LLMClient, prompt: Prompt, query: str, usage: _Usage, max_attempts: int
) -> TriageResponse:
    system, user = prompt.render(query)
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


def triage(
    query: str,
    *,
    client: LLMClient,
    prompt: Prompt,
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
    outcome, result, failure = "ok", None, None
    try:
        text = validate_query(query)
        result = _ask_until_valid(client, prompt, text, usage, max_attempts)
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
        input_hash=metrics.hash_text((query or "").strip()),
        query_chars=len((query or "").strip()),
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
