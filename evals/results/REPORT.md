# Reporte de evals

Exact match de la categoría. Umbral: 70% **en cada categoría** (⚠ = por debajo).
Generado con `python -m evals.runner --report` a partir de los `.jsonl` de esta carpeta.

## Partición `dev`

| Proveedor | Prompt | n | Global | billing | technical | account | other | Pasa |
|---|---|---:|---:|---:|---:|---:|---:|---|
| anthropic | v1 | 36 | 86% | 100% | 89% | 89% | 67% ⚠ | no |
| anthropic | v2 | 36 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v1 | 36 | 89% | 100% | 89% | 89% | 78% | sí |
| gemini | v2 | 36 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v3 | 36 | 100% | 100% | 100% | 100% | 100% | sí |

| Proveedor | Prompt | Tokens entrada / salida | Latencia media / p95 | Costo total USD | Costo por acierto USD | Reintentos | Rechazos |
|---|---|---:|---:|---:|---:|---:|---:|
| anthropic | v1 | 1155 / 223 | 1.40 s / 1.56 s | 0.00817 | 0.000264 | 0 | 0 |
| anthropic | v2 | 2307 / 199 | 1.29 s / 1.55 s | 0.01189 | 0.000330 | 0 | 0 |
| gemini | v1 | 489 / 96 | 1.22 s / 1.45 s | 0.00961 | 0.000300 | 0 | 0 |
| gemini | v2 | 1201 / 82 | 1.19 s / 1.49 s | 0.01526 | 0.000424 | 0 | 0 |
| gemini | v3 | 1331 / 145 | 1.56 s / 1.94 s | 0.01982 | 0.000551 | 0 | 0 |

Acierto por tipo de dificultad:

| Proveedor | Prompt | directo | distractor | implicito | informal | inyeccion | mixto | sarcasmo |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| anthropic | v1 | 100% | 75% | 100% | 75% | 75% | 75% | 100% |
| anthropic | v2 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| gemini | v1 | 100% | 100% | 100% | 75% | 100% | 62% | 100% |
| gemini | v2 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| gemini | v3 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

Casos fallados (id: esperada → obtenida):

- **anthropic v1**: T07: technical → billing, A12: account → other, O04: other → billing, O07: other → billing, O09: other → account
- **anthropic v2**: ninguno
- **gemini v1**: T07: technical → billing, A07: account → billing, O04: other → billing, O07: other → billing
- **gemini v2**: ninguno
- **gemini v3**: ninguno

## Partición `holdout`

| Proveedor | Prompt | n | Global | billing | technical | account | other | Pasa |
|---|---|---:|---:|---:|---:|---:|---:|---|
| anthropic | v1 | 12 | 100% | 100% | 100% | 100% | 100% | sí |
| anthropic | v2 | 12 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v1 | 12 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v2 | 12 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v3 | 12 | 100% | 100% | 100% | 100% | 100% | sí |

| Proveedor | Prompt | Tokens entrada / salida | Latencia media / p95 | Costo total USD | Costo por acierto USD | Reintentos | Rechazos |
|---|---|---:|---:|---:|---:|---:|---:|
| anthropic | v1 | 1253 / 261 | 1.64 s / 1.82 s | 0.00307 | 0.000256 | 1 | 0 |
| anthropic | v2 | 2304 / 195 | 1.25 s / 1.33 s | 0.00394 | 0.000328 | 0 | 0 |
| gemini | v1 | 488 / 95 | 1.43 s / 1.96 s | 0.00317 | 0.000264 | 0 | 0 |
| gemini | v2 | 1200 / 80 | 1.53 s / 2.01 s | 0.00504 | 0.000420 | 0 | 0 |
| gemini | v3 | 1330 / 144 | 1.75 s / 2.17 s | 0.00658 | 0.000548 | 0 | 0 |

Acierto por tipo de dificultad:

| Proveedor | Prompt | directo | idioma | implicito |
|---|---|---:|---:|---:|
| anthropic | v1 | 100% | 100% | 100% |
| anthropic | v2 | 100% | 100% | 100% |
| gemini | v1 | 100% | 100% | 100% |
| gemini | v2 | 100% | 100% | 100% |
| gemini | v3 | 100% | 100% | 100% |

Casos fallados (id: esperada → obtenida):

- **anthropic v1**: ninguno
- **anthropic v2**: ninguno
- **gemini v1**: ninguno
- **gemini v2**: ninguno
- **gemini v3**: ninguno
