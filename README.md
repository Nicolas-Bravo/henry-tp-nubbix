# henry-tp-nubbix

Servicio de triage de tickets de soporte para Nubbix: recibe una consulta en texto libre y devuelve
un JSON validado `{answer, confidence, category, actions}`, con `category` en
`billing | technical | account | other`.

**Estado:** la CLI clasifica con Gemini, Claude o mock y registra métricas. Prompts comparados con evals reales (`evals/results/REPORT.md`); por defecto Claude Haiku 5.5 con v2. Guardrails de entrada y salida medidos (`evals/results/ADVERSARIAL.md`). Extras: comparación de modelos (`evals/results/COMPARISON.md`) y caché de respuestas. Falta la documentación final.

## Cómo se construyó

Primero se armó el plan paso a paso ([`PLAN.md`](PLAN.md)): qué se construye, qué concepto de las clases
del módulo sostiene cada decisión y cómo se comprueba cada paso. Después se implementó siguiendo ese plan.

El desarrollo técnico se hizo con **Claude Code** (asistente de programación de Anthropic), que también
asistió en la redacción del plan. Cada paso queda en un commit separado.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # completar las claves
pip install -r requirements-dev.txt   # opcional: pruebas
```

## Uso

```bash
python -m src.main "me cobraron dos veces la suscripción" --verbose
python -m src.main "no puedo entrar a mi cuenta" --provider anthropic
python -m src.main "me falta una factura" --provider mock          # sin clave ni costo
python -m pytest -q                                                 # pruebas sin llamar a ninguna API
python -m evals.runner --prompt v1 v2 --provider gemini anthropic   # evals sobre la partición dev
python -m evals.adversarial --provider anthropic gemini             # ataques sin y con guardrails
python -m evals.compare                                             # comparación de modelos, sin llamadas
python -m src.main "¿cómo agrego un usuario?" --cache                 # reutiliza la respuesta de un ticket idéntico
```

La salida estándar lleva solo el JSON del contrato. Códigos de salida: `0` ok, `3` consulta inválida,
`4` contrato incumplido, `5` proveedor, `6` configuración.

## Estructura

| Ruta | Contenido |
|---|---|
| `PLAN.md` | Plan, conceptos aplicados y criterios de cada paso |
| `src/` | CLI, contrato, cliente multi-proveedor, guardrails, caché y métricas |
| `prompts/` | Prompts versionados en YAML y su changelog |
| `config/` | Umbrales de moderación |
| `evals/` | Dataset, runner y resultados de cada corrida |
| `data/` | Métricas por request (JSONL append-only) |
