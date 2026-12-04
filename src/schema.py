"""Contrato de entrada y salida, y errores tipados.

El esquema que se le entrega al modelo y la validación de lo que devuelve salen del mismo
modelo Pydantic: hay una sola fuente de verdad para categorías, acciones y rangos.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CATEGORIES = ("billing", "technical", "account", "other")

ACTIONS = (
    "share_help_article",
    "request_account_details",
    "request_error_details",
    "review_charge",
    "send_invoice",
    "open_technical_incident",
    "reset_access",
    "escalate_to_agent",
    "no_action",
)

Category = Literal[CATEGORIES]
Action = Literal[ACTIONS]

MIN_QUERY_CHARS = 3
MAX_QUERY_CHARS = 4000
MAX_ANSWER_CHARS = 1200
MAX_ACTIONS = 4


class TriageResponse(BaseModel):
    """Contrato público del servicio."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(
        min_length=1,
        max_length=MAX_ANSWER_CHARS,
        description="Primera respuesta breve para el cliente, en su idioma",
    )
    confidence: float = Field(
        ge=0.0, le=1.0, description="Seguridad en la categoría elegida, de 0 a 1"
    )
    category: Category = Field(description="Equipo que tiene que actuar")
    actions: list[Action] = Field(
        min_length=1,
        max_length=MAX_ACTIONS,
        description="Próximos pasos sugeridos al agente humano",
    )


class ReasonedTriageResponse(TriageResponse):
    """Variante interna para chain-of-thought: el razonamiento se valida y se descarta."""

    reasoning: str = Field(
        min_length=1,
        max_length=1500,
        description="Razonamiento breve, ANTES de decidir: qué pide el cliente y qué equipo actúa",
    )

    def to_contract(self) -> TriageResponse:
        return TriageResponse.model_validate(self.model_dump(exclude={"reasoning"}))


class TriageError(Exception):
    """Base de los errores del servicio. `exit_code` es el código de salida de la CLI."""

    exit_code = 1


class InvalidQueryError(TriageError):
    """La consulta no se puede procesar. No se reintenta: la tiene que corregir quien la envió."""

    exit_code = 3


class ContractError(TriageError):
    """Se agotaron los intentos sin una respuesta que cumpla el contrato."""

    exit_code = 4


class ModelRefusalError(ContractError):
    """El proveedor rechazó el pedido. No se reintenta ni se esquiva: lo mira una persona."""


class ProviderError(TriageError):
    """El proveedor falló (red, cuota, credenciales) y no hubo alternativa."""

    exit_code = 5


class ConfigError(TriageError):
    """Configuración incompleta o incoherente (variable de entorno, precio faltante)."""

    exit_code = 6


def validate_query(text: str) -> str:
    """Rechaza antes de gastar una llamada. Devuelve el texto sin espacios sobrantes."""
    clean = (text or "").strip()
    if len(clean) < MIN_QUERY_CHARS:
        raise InvalidQueryError(
            f"La consulta tiene que tener al menos {MIN_QUERY_CHARS} caracteres."
        )
    if len(clean) > MAX_QUERY_CHARS:
        raise InvalidQueryError(
            f"La consulta supera los {MAX_QUERY_CHARS} caracteres ({len(clean)})."
        )
    return clean


def tool_schema(model: type[BaseModel] = TriageResponse) -> dict[str, Any]:
    """JSON Schema de los argumentos de la herramienta.

    Si el modelo pide razonamiento, ese campo va primero: se escribe antes que la decisión.
    """
    schema = model.model_json_schema()
    if "reasoning" in schema["properties"]:
        properties = schema["properties"]
        schema["properties"] = {"reasoning": properties["reasoning"], **properties}
    return schema


def describe_errors(error: ValidationError) -> str:
    """Errores de validación en una línea, para devolvérselos al modelo en el reintento."""
    return "; ".join(
        f"{'.'.join(map(str, item['loc'])) or 'raíz'}: {item['msg']}" for item in error.errors()
    )
