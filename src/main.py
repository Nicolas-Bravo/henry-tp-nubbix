"""CLI de triage. Uso: python -m src.main "consulta" [--provider mock] [--prompt v1]"""

import argparse
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Triage de tickets de soporte de Nubbix.")
    parser.add_argument("query", help="consulta del usuario en texto libre")
    parser.add_argument("--provider", choices=["gemini", "anthropic", "mock"], default="mock")
    parser.add_argument("--prompt", default="v1", help="versión del prompt")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    parse_args(argv)
    print("Todavía no implementado (estructura base).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
