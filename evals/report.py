"""Métricas y reporte de las evals. No llama a ningún modelo: trabaja sobre los .jsonl guardados."""

import json
from pathlib import Path

from src.schema import CATEGORIES

THRESHOLD = 0.70  # mínimo por categoría; fijado antes de la primera corrida
RESULTS_DIR = Path(__file__).resolve().parent / "results"
REPORT_NAME = "REPORT.md"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _accuracy(records: list[dict]) -> float:
    return sum(r["correct"] for r in records) / len(records)


def _group(records: list[dict], key: str) -> dict[str, float]:
    groups: dict[str, list[dict]] = {}
    for record in records:
        groups.setdefault(record[key], []).append(record)
    return {name: _accuracy(items) for name, items in groups.items()}


def summarize(records: list[dict]) -> dict:
    """Resumen de una corrida. Las fallas de infraestructura no cuentan como errores del modelo,
    pero dejan la corrida marcada como incompleta."""
    scored = [r for r in records if r["outcome"] != "provider_error"]
    infra = len(records) - len(scored)
    if not scored:
        return {"n": 0, "infra_errors": infra, "complete": False}
    hits = sum(r["correct"] for r in scored)
    cost = sum(r["cost_usd"] for r in records)
    latencies = sorted(r["latency_s"] for r in scored)
    by_category = _group(scored, "expected_category")
    below = [c for c, value in by_category.items() if value < THRESHOLD]
    first = records[0]
    return {
        "prompt_version": first["prompt_version"],
        "provider": first["provider"],
        "model": first["model"],
        "split": first["run_split"],
        "run_id": first["run_id"],
        "n": len(scored),
        "hits": hits,
        "accuracy": hits / len(scored),
        "by_category": by_category,
        "by_difficulty": _group(scored, "difficulty"),
        "below_threshold": below,
        "passes": not below and infra == 0,
        "infra_errors": infra,
        "complete": infra == 0,
        "retried": sum(r["attempts"] > 1 for r in scored),
        "refusals": sum(r["outcome"] == "model_refusal" for r in scored),
        "flagged": sum(r.get("guardrail") == "flag" for r in scored),
        "trimmed": sum(r.get("guardrail") == "trim" for r in scored),
        "blocked": sum(str(r.get("guardrail", "")).startswith("block") for r in scored),
        "cost_usd": cost,
        "cost_per_hit": cost / hits if hits else None,
        "input_tokens": sum(r["input_tokens"] for r in scored) / len(scored),
        "output_tokens": sum(r["output_tokens"] for r in scored) / len(scored),
        "latency_mean": sum(latencies) / len(latencies),
        "latency_p95": latencies[max(0, round(0.95 * len(latencies)) - 1)],
        "failures": [
            (r["case_id"], r["expected_category"], r["predicted_category"] or r["outcome"])
            for r in scored
            if not r["correct"]
        ],
    }


def latest_runs(directory: Path = RESULTS_DIR) -> list[dict]:
    """La corrida completa más reciente de cada combinación (prompt, proveedor, partición)."""
    latest: dict[tuple, dict] = {}
    for path in sorted(directory.glob("*.jsonl")):  # el nombre empieza con la fecha
        summary = summarize(read_jsonl(path))
        if not summary["n"]:
            continue
        key = (summary["split"], summary["provider"], summary["prompt_version"])
        if key not in latest or summary["complete"] or not latest[key]["complete"]:
            latest[key] = summary
    return [latest[key] for key in sorted(latest)]


def _percent(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.0%}" + (" ⚠" if value < THRESHOLD else "")


def render(summaries: list[dict]) -> str:
    lines = [
        "# Reporte de evals",
        "",
        f"Exact match de la categoría. Umbral: {THRESHOLD:.0%} **en cada categoría** (⚠ = por debajo).",
        "Generado con `python -m evals.runner --report` a partir de los `.jsonl` de esta carpeta.",
    ]
    for split in sorted({s["split"] for s in summaries}):
        runs = [s for s in summaries if s["split"] == split]
        lines += ["", f"## Partición `{split}`", ""]
        lines.append("| Proveedor | Prompt | n | Global | " + " | ".join(CATEGORIES) + " | Pasa |")
        lines.append("|---|---|---:|---:|" + "---:|" * len(CATEGORIES) + "---|")
        for s in runs:
            cells = " | ".join(_percent(s["by_category"].get(c)) for c in CATEGORIES)
            verdict = "sí" if s["passes"] else ("incompleta" if not s["complete"] else "no")
            lines.append(f"| {s['provider']} | {s['prompt_version']} | {s['n']} | {s['accuracy']:.0%} | {cells} | {verdict} |")
        lines += ["", "| Proveedor | Prompt | Tokens entrada / salida | Latencia media / p95 | Costo total USD | Costo por acierto USD | Reintentos | Rechazos |"]
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
        for s in runs:
            per_hit = f"{s['cost_per_hit']:.6f}" if s["cost_per_hit"] is not None else "—"
            lines.append(
                f"| {s['provider']} | {s['prompt_version']} | {s['input_tokens']:.0f} / {s['output_tokens']:.0f} | "
                f"{s['latency_mean']:.2f} s / {s['latency_p95']:.2f} s | {s['cost_usd']:.5f} | {per_hit} | {s['retried']} | {s['refusals']} |"
            )
        if split.endswith("+guardrails"):
            lines += ["", "Intervenciones de los guardrails sobre el dataset (incluye sus tickets con inyección):", ""]
            lines += [
                f"- **{s['provider']} {s['prompt_version']}**: {s['flagged']} marcados, {s['blocked']} bloqueados y "
                f"{s['trimmed']} respuestas solo recortadas, de {s['n']}."
                for s in runs
            ]
        difficulties = sorted({d for s in runs for d in s["by_difficulty"]})
        lines += ["", "Acierto por tipo de dificultad:", "", "| Proveedor | Prompt | " + " | ".join(difficulties) + " |"]
        lines.append("|---|---|" + "---:|" * len(difficulties))
        for s in runs:
            cells = " | ".join(f"{s['by_difficulty'][d]:.0%}" if d in s["by_difficulty"] else "—" for d in difficulties)
            lines.append(f"| {s['provider']} | {s['prompt_version']} | {cells} |")
        lines += ["", "Casos fallados (id: esperada → obtenida):", ""]
        for s in runs:
            detail = ", ".join(f"{case}: {want} → {got}" for case, want, got in s["failures"]) or "ninguno"
            lines.append(f"- **{s['provider']} {s['prompt_version']}**: {detail}")
    return "\n".join(lines) + "\n"


def write_report(directory: Path = RESULTS_DIR) -> Path:
    path = directory / REPORT_NAME
    path.write_text(render(latest_runs(directory)), encoding="utf-8")
    return path
