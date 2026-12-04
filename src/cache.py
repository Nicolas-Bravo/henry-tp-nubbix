"""Caché de respuestas: el mismo ticket con la misma configuración no se paga dos veces.

La clave es un MD5 de todo lo que puede cambiar la respuesta (proveedor, modelo, texto del
prompt, política de guardrails y ticket). MD5 se usa como índice, no como protección: por eso el
salt de los logs entra en la clave y la carpeta de la caché no se versiona.
"""

import json
import os
import time
from collections.abc import Callable
from hashlib import md5
from pathlib import Path

from pydantic import ValidationError

from src.config import ROOT
from src.schema import TriageResponse

CACHE_DIR = ROOT / "data" / "cache"
DEFAULT_TTL_S = 24 * 3600


class ResponseCache:
    def __init__(self, directory: Path = CACHE_DIR, ttl_s: float = DEFAULT_TTL_S, clock: Callable[[], float] = time.time):
        self.directory = directory
        self.ttl_s = ttl_s
        self.clock = clock

    @staticmethod
    def key(*parts: str) -> str:
        salted = [os.getenv("LOG_SALT") or "salt-de-desarrollo", *parts]
        # json.dumps evita que ("ab", "c") y ("a", "bc") den la misma clave
        return md5(json.dumps(salted, ensure_ascii=False).encode("utf-8"), usedforsecurity=False).hexdigest()

    def get(self, key: str) -> TriageResponse | None:
        """Una entrada vencida, rota o que ya no cumple el contrato cuenta como ausente."""
        try:
            entry = json.loads((self.directory / f"{key}.json").read_text(encoding="utf-8"))
            if self.clock() - entry["stored_at"] > self.ttl_s:
                return None
            return TriageResponse.model_validate(entry["response"])
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            return None

    def put(self, key: str, response: TriageResponse) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        entry = {"stored_at": self.clock(), "response": response.model_dump()}
        target = self.directory / f"{key}.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
        temporary.replace(target)  # escritura atómica: nunca queda una entrada a medias
