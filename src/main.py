"""CLI de triage.

    python -m src.main "me cobraron dos veces" [--provider gemini|anthropic|mock] [--prompt v1]

stdout lleva únicamente el JSON del contrato; diagnósticos y errores van a stderr.
Códigos de salida: 0 ok · 3 consulta inválida · 4 contrato incumplido · 5 proveedor · 6 configuración.
"""

import argparse
import json
import sys
from pathlib import Path

from src.cache import CACHE_DIR, ResponseCache
from src.config import PROVIDERS, default_provider
from src.guardrails import SECURITY_LOG, Guardrails
from src.llm_client import LLMClient
from src.metrics import METRICS_FILE
from src.prompts import load_prompt
from src.providers import MockProvider
from src.schema import TriageError
from src.triage import triage

DEFAULT_PROMPT = "v2"  # elegido por las evals (ver README)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m src.main", description="Triage de tickets de soporte de Nubbix.")
    parser.add_argument("query", help="ticket en texto libre; '-' para leerlo de la entrada estándar")
    parser.add_argument("--provider", choices=PROVIDERS, help="por defecto, LLM_PROVIDER del entorno")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help=f"versión del prompt (por defecto {DEFAULT_PROMPT})")
    parser.add_argument("--no-fallback", action="store_true", help="no usar el proveedor de respaldo")
    parser.add_argument("--metrics", type=Path, default=METRICS_FILE, help="archivo JSONL de métricas")
    parser.add_argument("--no-guardrails", action="store_true", help="apagar los guardrails (solo para comparar)")
    parser.add_argument("--security-log", type=Path, default=SECURITY_LOG, help="archivo JSONL de eventos de seguridad")
    parser.add_argument("--cache", action="store_true", help="reutilizar la respuesta de un ticket idéntico (24 h)")
    parser.add_argument("--cache-dir", type=Path, default=CACHE_DIR, help="carpeta de la caché")
    parser.add_argument("--verbose", action="store_true", help="mostrar tokens, latencia y costo en stderr")
    parser.add_argument(
        "--mock-scenario", help="solo con --provider mock; lista separada por comas, p. ej. invalid_category,ok"
    )
    return parser.parse_args(argv)


def build_client(args: argparse.Namespace) -> LLMClient:
    provider = args.provider or default_provider()
    overrides = None
    if args.mock_scenario:
        if provider != "mock":
            raise SystemExit("--mock-scenario solo se usa con --provider mock")
        overrides = {"mock": MockProvider(args.mock_scenario.split(","))}
    return LLMClient(provider, fallback=not args.no_fallback, providers=overrides)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    query = sys.stdin.read() if args.query == "-" else args.query
    try:
        result = triage(
            query,
            client=build_client(args),
            prompt=load_prompt(args.prompt),
            guard=None if args.no_guardrails else Guardrails(log_path=args.security_log),
            cache=ResponseCache(args.cache_dir) if args.cache else None,
            metrics_path=args.metrics,
        )
    except TriageError as error:
        print(json.dumps({"error": type(error).__name__, "detail": str(error)}, ensure_ascii=False), file=sys.stderr)
        return error.exit_code
    print(json.dumps(result.response.model_dump(), ensure_ascii=False, indent=2))
    if args.verbose:
        record = result.record
        print(
            f"request {record.request_id} · {record.provider}/{record.model} · prompt {record.prompt_version} · "
            f"{record.prompt_tokens}+{record.completion_tokens} tokens · {record.latency_s}s · "
            f"USD {record.cost_usd:.6f} · intentos {record.attempts} · guardrail {record.guardrail}"
            + (" · desde caché" if record.cache_hit else ""),
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
