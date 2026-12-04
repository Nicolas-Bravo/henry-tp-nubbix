"""Cliente multi-proveedor: reintentos con backoff, circuit breaker y fallback.

Reintentar es seguro porque clasificar un ticket no tiene efectos secundarios.
"""

import random
import time
from collections.abc import Callable

from src.config import FALLBACKS, Params
from src.providers import LLMResponse, Provider, ProviderAPIError, ToolSpec, build_provider
from src.schema import ProviderError

# 401/403/404: este proveedor no está disponible para nosotros; otro puede responder.
# 400/422 no entran: es un pedido mal armado y hay que verlo, no taparlo con otro proveedor.
_UNAVAILABLE_STATUS = (401, 403, 404)

Sleep = Callable[[float], None]


def backoff_delay(attempt: int, retry_after: float | None, params: Params, jitter: float) -> float:
    """Espera antes del próximo intento. `jitter` es un número entre 0 y 1.

    Si el servidor sugiere cuánto esperar, se respeta; si no, la espera se duplica en cada
    intento. El componente aleatorio evita que muchos clientes reintenten a la vez.
    """
    spread = jitter * params.backoff_base_s
    if retry_after is not None:
        return min(retry_after, params.backoff_cap_s) + spread
    return min(params.backoff_base_s * 2 ** (attempt - 1) + spread, params.backoff_cap_s)


def call_with_retries(
    provider: Provider,
    system: str,
    user: str,
    tool: ToolSpec,
    params: Params,
    sleep: Sleep = time.sleep,
) -> LLMResponse:
    """Reintenta solo lo que puede arreglarse solo (429, 5xx, red), con un tope."""
    for attempt in range(1, params.max_api_attempts + 1):
        try:
            return provider.call(system, user, tool)
        except ProviderAPIError as error:
            if not error.retryable or attempt == params.max_api_attempts:
                raise
            sleep(backoff_delay(attempt, error.retry_after, params, random.random()))
    raise AssertionError("max_api_attempts tiene que ser al menos 1")


class CircuitBreaker:
    """Tras varias fallas seguidas deja de insistir durante un rato."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 30.0, clock: Callable[[], float] = time.monotonic):
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self.clock = clock
        self.failures = 0
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        return self.clock() - self.opened_at >= self.cooldown_s  # "medio abierto": un intento de prueba

    def record_success(self) -> None:
        self.failures, self.opened_at = 0, None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = self.clock()


class LLMClient:
    """Intenta el proveedor principal y, si no está disponible, el de respaldo."""

    def __init__(
        self,
        provider: str,
        *,
        fallback: bool = True,
        params: Params | None = None,
        providers: dict[str, Provider] | None = None,
        sleep: Sleep = time.sleep,
    ):
        self.params = params or Params()
        secondary = FALLBACKS.get(provider) if fallback else None
        self.chain = [name for name in (provider, secondary) if name]
        self._providers = dict(providers or {})
        self.breakers = {name: CircuitBreaker() for name in self.chain}
        self.sleep = sleep

    def _provider(self, name: str) -> Provider:
        if name not in self._providers:
            self._providers[name] = build_provider(name, self.params)
        return self._providers[name]

    def ask(
        self, system: str, user: str, tool: ToolSpec, allowed: tuple[str, ...] | None = None
    ) -> LLMResponse:
        """`allowed` limita la cadena a los proveedores compatibles con el prompt en uso."""
        failures = []
        for name in (name for name in self.chain if allowed is None or name in allowed):
            breaker = self.breakers[name]
            if not breaker.allow():
                failures.append(f"{name}: circuito abierto")
                continue
            try:
                response = call_with_retries(self._provider(name), system, user, tool, self.params, self.sleep)
            except ProviderAPIError as error:
                failures.append(f"{name}: {error}")
                if not (error.retryable or error.status in _UNAVAILABLE_STATUS):
                    break
                breaker.record_failure()
                continue
            breaker.record_success()
            return response
        raise ProviderError("Ningún proveedor respondió. " + " | ".join(failures))
