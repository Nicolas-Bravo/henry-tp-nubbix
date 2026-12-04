"""Configuración: variables de entorno, parámetros de las llamadas y precios."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from src.schema import ConfigError

ROOT = Path(__file__).resolve().parent.parent
PRICING_FILE = ROOT / "pricing.json"

load_dotenv(ROOT / ".env")  # no pisa variables que ya estén definidas en el entorno

PROVIDERS = ("gemini", "anthropic", "mock")
DEFAULT_MODELS = {
    "gemini": "gemini-3.1-flash-lite",
    "anthropic": "claude-haiku-5-5",
    "mock": "mock",
}
FALLBACKS = {"gemini": "anthropic", "anthropic": "gemini", "mock": None}


@dataclass(frozen=True)
class Params:
    """Parámetros de las llamadas, elegidos para una clasificación corta y estable."""

    temperature: float = 0.0  # solo Gemini: Claude Haiku 5.5 no acepta parámetros de muestreo
    max_tokens: int = 900  # alcanza para razonamiento + contrato y corta respuestas desbocadas
    timeout_s: float = 30.0
    max_api_attempts: int = 4
    backoff_base_s: float = 1.0
    backoff_cap_s: float = 60.0


def default_provider() -> str:
    provider = os.getenv("LLM_PROVIDER", "anthropic").strip().lower()
    if provider not in PROVIDERS:
        raise ConfigError(f"LLM_PROVIDER='{provider}' no es válido. Opciones: {', '.join(PROVIDERS)}.")
    return provider


def model_for(provider: str) -> str:
    if provider == "mock":
        return DEFAULT_MODELS["mock"]
    return os.getenv(f"{provider.upper()}_MODEL") or DEFAULT_MODELS[provider]


def load_pricing(path: Path = PRICING_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Costo a partir del uso informado por la API y los precios fechados de pricing.json."""
    prices = load_pricing()["models"].get(model)
    if prices is None:
        raise ConfigError(f"No hay precio para el modelo '{model}' en pricing.json.")
    return (input_tokens * prices["input"] + output_tokens * prices["output"]) / 1_000_000
