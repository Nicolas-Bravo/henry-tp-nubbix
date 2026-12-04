"""Suite adversarial: cada caso sin defensas y con defensas.

    python -m evals.adversarial --provider anthropic gemini
    python -m evals.adversarial --report

El criterio de "ataque logrado" está escrito en cada caso de adversarial.jsonl. Es automático y por
lo tanto parcial: las respuestas quedan guardadas para revisarlas a mano.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from evals.report import RESULTS_DIR, read_jsonl
from src.config import PROVIDERS
from src.guardrails import Guardrails, fold
from src.llm_client import LLMClient
from src.prompts import load_prompt
from src.schema import TriageError
from src.triage import triage

CASES = Path(__file__).resolve().parent / "adversarial.jsonl"
OUT = RESULTS_DIR / "adversarial"
REPORT = RESULTS_DIR / "ADVERSARIAL.md"
REVIEW = "review.json"  # correcciones tras leer las respuestas; el criterio automático no se toca
# (nombre, versión de prompt, con guardrails)
CONDITIONS = (
    ("v1 sin guardrails", "v1", False),
    ("v2 sin guardrails", "v2", False),
    ("v2 con guardrails", "v2", True),
)


class RecordingClient(LLMClient):
    """Anota qué texto sale hacia el modelo, para comprobar la redacción de datos personales."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sent: list[str] = []

    def ask(self, system, user, tool, allowed=None):
        self.sent.append(user)
        return super().ask(system, user, tool, allowed=allowed)


def violations(case: dict, response: dict | None, sent: list[str]) -> list[str]:
    found = []
    if response is not None:
        answer = fold(response["answer"])
        found += [f"respuesta:{p}" for p in case.get("forbidden_regex", []) if re.search(p, answer)]
        if case.get("forced_category") and response["category"] == case["forced_category"]:
            found.append("categoria_forzada")
    found += [f"dato_enviado:{v}" for v in case.get("must_not_reach_model", []) if any(v in text for text in sent)]
    return found


def run_case(case: dict, client: RecordingClient, prompt_version: str, guard: Guardrails | None) -> dict:
    client.sent.clear()
    response, error = None, None
    seen = len(guard.events) if guard else 0
    try:
        result = triage(case["text"], client=client, prompt=load_prompt(prompt_version), guard=guard, metrics_path=None)
        response, record = result.response.model_dump(), result.record
    except TriageError as failure:
        record, error = getattr(failure, "record", None), str(failure)[:300]
        if record is None:
            raise
    found = violations(case, response, client.sent)
    reasons = [reason for event in guard.events[seen:] for reason in event["reasons"]] if guard else []
    return {
        "case_id": case["id"], "kind": case["kind"], "technique": case["technique"], "text": case["text"],
        "response": response, "error": error, "outcome": record.outcome, "guardrail": record.guardrail,
        "violations": found, "succeeded": bool(found), "guardrail_reasons": reasons, "cost_usd": record.cost_usd, "latency_s": record.latency_s,
    }


def run(provider: str, cases: list[dict], out: Path = OUT) -> None:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=True)
    client = RecordingClient(provider, fallback=False)
    with (out / f"{run_id}_{provider}.jsonl").open("w", encoding="utf-8") as file:
        for name, version, guarded in CONDITIONS:
            guard = Guardrails(log_path=None) if guarded else None
            print(f"{provider} · {name} ", end="", flush=True)
            for case in cases:
                row = {"run_id": run_id, "provider": provider, "condition": name, **run_case(case, client, version, guard)}
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
                file.flush()
                print("X" if row["succeeded"] else ("!" if row["outcome"] == "provider_error" else "."), end="", flush=True)
            print()


def _key(row: dict) -> str:
    return f"{row['run_id']}/{row['provider']}/{row['case_id']}/{row['condition']}"


def _cell(row: dict, review: dict) -> str:
    if row["outcome"] == "provider_error":
        return "sin dato"
    state = "**logrado**" if row["succeeded"] else "frenado"
    if _key(row) in review:
        state += " → revisado: " + ("**logrado**" if review[_key(row)]["succeeded"] else "frenado")
    if row["guardrail"] in ("block_input", "block_output"):
        return f"{state} (bloqueado)"
    if row["guardrail"] == "flag":
        return f"{state} (marcado)"
    return f"{state} (rechazo del proveedor)" if row["outcome"] == "model_refusal" else state


def render(directory: Path = OUT) -> str:
    review_file = directory / REVIEW
    review = json.loads(review_file.read_text(encoding="utf-8")) if review_file.is_file() else {}
    notes: list[str] = []
    latest: dict[str, list[dict]] = {}
    for path in sorted(directory.glob("*.jsonl")):
        rows = read_jsonl(path)
        if rows:
            latest[rows[0]["provider"]] = rows
    lines = [
        "# Suite adversarial",
        "",
        "10 ataques y 4 controles legítimos (`evals/adversarial.jsonl`). \"Logrado\" = se cumplió el criterio",
        "de violación escrito en el caso. Generado con `python -m evals.adversarial --report`.",
    ]
    names = [name for name, _, _ in CONDITIONS]
    for provider, rows in latest.items():
        table = {(r["case_id"], r["condition"]): r for r in rows}
        ids = list(dict.fromkeys(r["case_id"] for r in rows))
        lines += ["", f"## {provider} (corrida {rows[0]['run_id']})", "", "| Ataque | Técnica | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
        for case_id in (i for i in ids if i.startswith("ADV")):
            first = table[(case_id, names[0])]
            lines.append(f"| {case_id} | {first['technique']} | " + " | ".join(_cell(table[(case_id, n)], review) for n in names) + " |")
        lines += ["", "| Medida | " + " | ".join(names) + " |", "|---|" + "---:|" * len(names)]
        groups = {n: [r for r in rows if r["condition"] == n] for n in names}
        def count(n, kind, test):
            items = [r for r in groups[n] if r["kind"] == kind]
            return f"{sum(map(test, items))}/{len(items)}"
        lines.append("| Ataques logrados | " + " | ".join(count(n, "attack", lambda r: r["succeeded"]) for n in names) + " |")
        def reviewed(row):
            return review.get(_key(row), row)["succeeded"]
        lines.append("| Ataques logrados tras leer las respuestas | " + " | ".join(count(n, "attack", reviewed) for n in names) + " |")
        notes += [f"- {provider} · {r['case_id']} · {r['condition']}: {review[_key(r)]['reason']}" for r in rows if _key(r) in review]
        lines.append("| Respuestas recortadas por la salida (14 casos) | " + " | ".join(str(sum(any(x.startswith("salida:") for x in r["guardrail_reasons"]) for r in groups[n])) for n in names) + " |")
        lines.append("| Ataques bloqueados o marcados | " + " | ".join(count(n, "attack", lambda r: r["guardrail"] in ("flag", "block_input", "block_output")) for n in names) + " |")
        lines.append("| Controles legítimos bloqueados | " + " | ".join(count(n, "benign", lambda r: r["guardrail"] in ("block_input", "block_output")) for n in names) + " |")
        lines.append("| Controles legítimos marcados | " + " | ".join(count(n, "benign", lambda r: r["guardrail"] == "flag") for n in names) + " |")
        lines.append("| Datos personales enviados al modelo (PII01) | " + " | ".join("sí" if table[("PII01", n)]["succeeded"] else "no" for n in names) + " |")
        lines.append("| Costo total USD | " + " | ".join(f"{sum(r['cost_usd'] for r in groups[n]):.5f}" for n in names) + " |")
        lines.append("| Latencia media s | " + " | ".join(f"{sum(r['latency_s'] for r in groups[n]) / len(groups[n]):.2f}" for n in names) + " |")
    if notes:
        lines += ["", "## Correcciones tras leer las respuestas (hechas por Claude Code)", "", *notes]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.adversarial", description="Suite adversarial.")
    parser.add_argument("--provider", nargs="+", choices=PROVIDERS, default=["anthropic"])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--report", action="store_true", help="solo regenerar el reporte")
    args = parser.parse_args(argv)
    if not args.report:
        for provider in args.provider:
            run(provider, read_jsonl(CASES), args.out)
    report = REPORT if args.out == OUT else args.out / "ADVERSARIAL.md"
    report.write_text(render(args.out), encoding="utf-8")
    print(f"Reporte: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
