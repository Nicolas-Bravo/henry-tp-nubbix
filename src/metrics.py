"""Métricas: una línea JSON por request en data/metrics.jsonl (append-only).

No se guarda el texto del cliente, solo un hash con salt que permite reconocer repetidos.
"""

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from src.config import ROOT

METRICS_FILE = ROOT / "data" / "metrics.jsonl"


def hash_text(text: str) -> str:
    salt = os.getenv("LOG_SALT") or "salt-de-desarrollo"
    return sha256((salt + text).encode("utf-8")).hexdigest()[:16]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class RequestMetrics:
    timestamp: str
    request_id: str
    provider: str  # el que respondió (puede ser el de respaldo)
    requested_provider: str
    model: str
    prompt_version: str
    prompt_tokens: int  # suma de todos los intentos: todos se cobran
    completion_tokens: int
    total_tokens: int
    latency_s: float  # de punta a punta, con reintentos y esperas
    cost_usd: float
    attempts: int  # respuestas del modelo evaluadas contra el contrato
    outcome: str  # ok | contract_error | model_refusal | provider_error | invalid_query
    input_hash: str
    query_chars: int
    guardrail: str = "off"  # off | allow | trim | flag | block_input | block_output | cached
    cache_hit: bool = False


def append(record: RequestMetrics, path: Path = METRICS_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")


def read(path: Path = METRICS_FILE) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
