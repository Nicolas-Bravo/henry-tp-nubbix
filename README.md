# henry-tp-nubbix

Servicio de triage de tickets de soporte para Nubbix: recibe una consulta en texto libre y devuelve
un JSON validado `{answer, confidence, category, actions}`, con `category` en
`billing | technical | account | other`.

**Estado:** plan y estructura base. La CLI todavía no clasifica.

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
```

## Uso previsto

```bash
python -m src.main "me cobraron dos veces la suscripción" --provider mock
```

## Estructura

| Ruta | Contenido |
|---|---|
| `PLAN.md` | Plan, conceptos aplicados y criterios de cada paso |
| `src/` | CLI, contrato, cliente multi-proveedor, guardrails, caché y métricas |
| `prompts/` | Prompts versionados en YAML y su changelog |
| `config/` | Umbrales de moderación |
| `evals/` | Dataset, runner y resultados de cada corrida |
| `data/` | Métricas por request (JSONL append-only) |
