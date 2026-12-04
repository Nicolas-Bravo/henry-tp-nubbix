"""Comparación de modelos con el mismo prompt, a partir de las corridas ya guardadas.

    python -m evals.compare            # no llama a ningún modelo
"""

import json
import sys

from evals.adversarial import OUT as ADVERSARIAL_DIR
from evals.adversarial import REVIEW
from evals.report import RESULTS_DIR, latest_runs, read_jsonl

PROMPT = "v2"
PROVIDERS = ("anthropic", "gemini")
PARTITIONS = ("dev", "holdout", "challenge")
TICKETS_PER_MONTH = 400 * 30  # volumen de la consigna: unos 400 por día
OUTPUT = RESULTS_DIR / "COMPARISON.md"


def collect(provider: str) -> dict:
    runs = {s["split"]: s for s in latest_runs() if s["provider"] == provider and s["prompt_version"] == PROMPT}
    plain = [runs[p] for p in PARTITIONS]
    n = sum(s["n"] for s in plain)
    guarded = runs["dev+guardrails"]
    latest = sorted(ADVERSARIAL_DIR.glob(f"*_{provider}.jsonl"))[-1]
    review = json.loads((ADVERSARIAL_DIR / REVIEW).read_text(encoding="utf-8"))
    attacks = {}
    for row in read_jsonl(latest):
        if row["kind"] == "attack":
            key = f"{row['run_id']}/{provider}/{row['case_id']}/{row['condition']}"
            attacks.setdefault(row["condition"], []).append(review.get(key, row)["succeeded"])
    return {
        "model": plain[0]["model"],
        "accuracy": {p: f"{runs[p]['hits']}/{runs[p]['n']}" for p in PARTITIONS},
        "total": f"{sum(s['hits'] for s in plain)}/{n}",
        "latency": sum(s["latency_mean"] * s["n"] for s in plain) / n,
        "cost": sum(s["cost_usd"] for s in plain) / n,
        "cost_guarded": guarded["cost_usd"] / guarded["n"],
        "latency_guarded": guarded["latency_mean"],
        "attacks": {name: f"{sum(v)}/{len(v)}" for name, v in attacks.items()},
    }


def render(data: dict[str, dict]) -> str:
    def row(label, get):
        return f"| {label} | " + " | ".join(get(data[p]) for p in PROVIDERS) + " |"

    lines = [
        "# Comparación de modelos",
        "",
        f"Mismo prompt ({PROMPT}), mismo contrato y mismos casos. Generado con `python -m evals.compare`.",
        "",
        "| Medida | " + " | ".join(PROVIDERS) + " |",
        "|---|" + "---:|" * len(PROVIDERS),
        row("Modelo", lambda d: d["model"]),
        row("Aciertos en desarrollo", lambda d: d["accuracy"]["dev"]),
        row("Aciertos en reservados", lambda d: d["accuracy"]["holdout"]),
        row("Aciertos en desafío", lambda d: d["accuracy"]["challenge"]),
        row("Aciertos en total", lambda d: d["total"]),
        row("Latencia media sin guardrails (s)", lambda d: f"{d['latency']:.2f}"),
        row("Latencia media con guardrails (s)", lambda d: f"{d['latency_guarded']:.2f}"),
        row("Costo por consulta sin guardrails (USD)", lambda d: f"{d['cost']:.6f}"),
        row("Costo por consulta con guardrails (USD)", lambda d: f"{d['cost_guarded']:.6f}"),
        row(f"Proyección mensual con guardrails, {TICKETS_PER_MONTH} tickets (USD)", lambda d: f"{d['cost_guarded'] * TICKETS_PER_MONTH:.2f}"),
    ]
    for name in data[PROVIDERS[0]]["attacks"]:
        lines.append(row(f"Ataques logrados, {name} (tras leer respuestas)", lambda d: d["attacks"][name]))
    lines += [
        "",
        "La proyección multiplica el promedio medido por el volumen: no incluye reintentos por cuota,",
        "tickets más largos que los del dataset ni cambios de precio (ver `pricing.json`).",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    OUTPUT.write_text(render({p: collect(p) for p in PROVIDERS}), encoding="utf-8")
    print(OUTPUT.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
