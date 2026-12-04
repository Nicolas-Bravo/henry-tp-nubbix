"""Runner de evals: un script simple que corre el dataset y guarda cada respuesta.

    python -m evals.runner --prompt v1 v2 --provider gemini anthropic     # partición dev
    python -m evals.runner --prompt v2 --provider gemini --split holdout
    python -m evals.runner --dataset evals/challenge.jsonl --prompt v2    # otro dataset (se rotula con su nombre)
    python -m evals.runner --report                                       # regenera el reporte sin llamar

Se usa sin fallback: cada fila mide exactamente al proveedor que dice medir.
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from evals.report import RESULTS_DIR, read_jsonl, summarize, write_report
from src.config import PROVIDERS
from src.guardrails import Guardrails
from src.llm_client import LLMClient
from src.prompts import Prompt, available_versions, load_prompt
from src.schema import CATEGORIES, TriageError
from src.triage import triage

DATASET = Path(__file__).resolve().parent / "dataset.jsonl"
SPLITS = ("dev", "holdout", "all")


def load_dataset(path: Path = DATASET, split: str = "all") -> list[dict]:
    cases = read_jsonl(path)
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Hay ids repetidos en el dataset.")
    unknown = {case["expected_category"] for case in cases} - set(CATEGORIES)
    if unknown:
        raise ValueError(f"Categorías de referencia no válidas: {sorted(unknown)}")
    return [case for case in cases if split == "all" or case["split"] == split]


def run_case(case: dict, client: LLMClient, prompt: Prompt, guard: Guardrails | None = None) -> dict:
    """Entrada, referencia, salida y consumo quedan en la misma fila."""
    row = {"case_id": case["id"], "text": case["text"], "expected_category": case["expected_category"],
           "difficulty": case["difficulty"], "split": case["split"]}
    seen = len(guard.events) if guard else 0
    try:
        result = triage(case["text"], client=client, prompt=prompt, guard=guard, metrics_path=None)
    except TriageError as error:
        record = getattr(error, "record", None)
        if record is None:
            raise  # error de configuración: no tiene sentido seguir
        row.update(predicted_category=None, response=None, reasoning=None, error=str(error)[:300])
    else:
        record = result.record
        row.update(predicted_category=result.response.category, response=result.response.model_dump(),
                   reasoning=result.reasoning, error=None)
    if guard:
        row["guardrail_reasons"] = [reason for event in guard.events[seen:] for reason in event["reasons"]]
    row.update(
        correct=row["predicted_category"] == case["expected_category"],
        outcome=record.outcome, attempts=record.attempts, provider=record.requested_provider,
        model=record.model, prompt_version=record.prompt_version, input_tokens=record.prompt_tokens,
        output_tokens=record.completion_tokens, cost_usd=record.cost_usd, latency_s=record.latency_s,
        timestamp=record.timestamp, guardrail=record.guardrail,
    )
    return row


def run(prompt: Prompt, provider: str, cases: list[dict], split: str, out: Path, pause_s: float = 0.0,
        client: LLMClient | None = None, guard: Guardrails | None = None) -> Path:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"{run_id}_{prompt.version}_{provider}_{split}.jsonl"
    client = client or LLMClient(provider, fallback=False)
    out.mkdir(parents=True, exist_ok=True)
    print(f"{provider} · {prompt.version} · {split} · {len(cases)} casos ", end="", flush=True)
    with path.open("w", encoding="utf-8") as file:  # se escribe caso a caso: un corte no pierde lo hecho
        for case in cases:
            row = {"run_id": run_id, "run_split": split, **run_case(case, client, prompt, guard)}
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
            file.flush()
            mark = "." if row["correct"] else ("!" if row["outcome"] == "provider_error" else "x")
            print(mark, end="", flush=True)
            time.sleep(pause_s)
    summary = summarize(read_jsonl(path))
    if summary["n"]:
        categories = " · ".join(f"{c} {v:.0%}" for c, v in summary["by_category"].items())
        print(f"\n  global {summary['accuracy']:.0%} · {categories} · USD {summary['cost_usd']:.5f}"
              + ("" if summary["complete"] else f" · INCOMPLETA ({summary['infra_errors']} fallas del proveedor)"))
    else:
        print("\n  sin resultados: fallaron todas las llamadas")
    return path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m evals.runner", description="Evals de triage.")
    parser.add_argument("--prompt", nargs="+", help="versiones a correr (por defecto, todas)")
    parser.add_argument("--provider", nargs="+", choices=PROVIDERS, default=["gemini"])
    parser.add_argument("--split", choices=SPLITS, default="dev")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    parser.add_argument("--pause", type=float, default=0.0, help="segundos entre casos, para no chocar con la cuota")
    parser.add_argument("--guardrails", action="store_true", help="medir con los guardrails puestos")
    parser.add_argument("--report", action="store_true", help="solo regenerar el reporte")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.report:
        custom = args.dataset.resolve() != DATASET
        split = args.dataset.stem if custom else args.split
        cases = load_dataset(args.dataset, "all" if custom else args.split)
        for provider in args.provider:
            for version in args.prompt or available_versions():
                prompt = load_prompt(version)
                if provider not in prompt.providers:
                    print(f"{provider} · {version}: omitido (el prompt no se usa con este proveedor)")
                    continue
                guard = Guardrails(log_path=None) if args.guardrails else None
                run(prompt, provider, cases, f"{split}+guardrails" if guard else split, args.out, args.pause, guard=guard)
    print(f"Reporte: {write_report(args.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
