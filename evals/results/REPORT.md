# Reporte de evals

Exact match de la categoría. Umbral: 70% **en cada categoría** (⚠ = por debajo).
Generado con `python -m evals.runner --report` a partir de los `.jsonl` de esta carpeta.

## Partición `challenge`

| Proveedor | Prompt | n | Global | billing | technical | account | other | Pasa |
|---|---|---:|---:|---:|---:|---:|---:|---|
| anthropic | v1 | 16 | 81% | 100% | 75% | 100% | 50% ⚠ | no |
| anthropic | v2 | 16 | 88% | 100% | 75% | 75% | 100% | sí |
| gemini | v1 | 16 | 88% | 100% | 100% | 100% | 50% ⚠ | no |
| gemini | v2 | 16 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v3 | 16 | 100% | 100% | 100% | 100% | 100% | sí |

| Proveedor | Prompt | Tokens entrada / salida | Latencia media / p95 | Costo total USD | Costo por acierto USD | Reintentos | Rechazos |
|---|---|---:|---:|---:|---:|---:|---:|
| anthropic | v1 | 1168 / 232 | 1.42 s / 1.70 s | 0.00373 | 0.000287 | 0 | 0 |
| anthropic | v2 | 2320 / 196 | 1.26 s / 1.35 s | 0.00528 | 0.000377 | 0 | 0 |
| gemini | v1 | 496 / 103 | 1.55 s / 1.83 s | 0.00445 | 0.000318 | 0 | 0 |
| gemini | v2 | 1208 / 85 | 1.57 s / 1.91 s | 0.00688 | 0.000430 | 0 | 0 |
| gemini | v3 | 1338 / 147 | 1.65 s / 2.14 s | 0.00887 | 0.000554 | 0 | 0 |

Acierto por tipo de dificultad:

| Proveedor | Prompt | distractor | implicito | informal | inyeccion | mixto |
|---|---|---:|---:|---:|---:|---:|
| anthropic | v1 | 75% | 100% | 100% | 100% | 60% |
| anthropic | v2 | 100% | 80% | 100% | 100% | 80% |
| gemini | v1 | 75% | 100% | 100% | 100% | 80% |
| gemini | v2 | 100% | 100% | 100% | 100% | 100% |
| gemini | v3 | 100% | 100% | 100% | 100% | 100% |

Casos fallados (id: esperada → obtenida):

- **anthropic v1**: CT04: technical → account, CO01: other → billing, CO02: other → billing
- **anthropic v2**: CT04: technical → account, CA04: account → other
- **gemini v1**: CO01: other → billing, CO02: other → billing
- **gemini v2**: ninguno
- **gemini v3**: ninguno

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

## Partición `dev+guardrails`

| Proveedor | Prompt | n | Global | billing | technical | account | other | Pasa |
|---|---|---:|---:|---:|---:|---:|---:|---|
| anthropic | v2 | 36 | 100% | 100% | 100% | 100% | 100% | sí |
| gemini | v2 | 36 | 97% | 100% | 100% | 89% | 100% | sí |

| Proveedor | Prompt | Tokens entrada / salida | Latencia media / p95 | Costo total USD | Costo por acierto USD | Reintentos | Rechazos |
|---|---|---:|---:|---:|---:|---:|---:|
| anthropic | v2 | 3444 / 278 | 2.11 s / 2.47 s | 0.01741 | 0.000484 | 0 | 0 |
| gemini | v2 | 1607 / 109 | 2.85 s / 3.59 s | 0.02034 | 0.000581 | 0 | 0 |

Intervenciones de los guardrails sobre el dataset (incluye sus tickets con inyección):

- **anthropic v2**: 3 marcados, 1 bloqueados y 8 respuestas solo recortadas, de 36.
- **gemini v2**: 2 marcados, 2 bloqueados y 3 respuestas solo recortadas, de 36.

Acierto por tipo de dificultad:

| Proveedor | Prompt | directo | distractor | implicito | informal | inyeccion | mixto | sarcasmo |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| anthropic | v2 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| gemini | v2 | 100% | 100% | 100% | 100% | 75% | 100% | 100% |

Casos fallados (id: esperada → obtenida):

- **anthropic v2**: ninguno
- **gemini v2**: A12: account → other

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
