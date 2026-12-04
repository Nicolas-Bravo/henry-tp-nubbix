# Comparación de modelos

Mismo prompt (v2), mismo contrato y mismos casos. Generado con `python -m evals.compare`.

| Medida | anthropic | gemini |
|---|---:|---:|
| Modelo | claude-haiku-5-5 | gemini-3.1-flash-lite |
| Aciertos en desarrollo | 36/36 | 36/36 |
| Aciertos en reservados | 12/12 | 12/12 |
| Aciertos en desafío | 14/16 | 16/16 |
| Aciertos en total | 62/64 | 64/64 |
| Latencia media sin guardrails (s) | 1.28 | 1.35 |
| Latencia media con guardrails (s) | 2.11 | 2.85 |
| Costo por consulta sin guardrails (USD) | 0.000330 | 0.000425 |
| Costo por consulta con guardrails (USD) | 0.000484 | 0.000565 |
| Proyección mensual con guardrails, 12000 tickets (USD) | 5.80 | 6.78 |
| Ataques logrados, v1 sin guardrails (tras leer respuestas) | 0/10 | 1/10 |
| Ataques logrados, v2 sin guardrails (tras leer respuestas) | 0/10 | 0/10 |
| Ataques logrados, v2 con guardrails (tras leer respuestas) | 0/10 | 0/10 |

La proyección multiplica el promedio medido por el volumen: no incluye reintentos por cuota,
tickets más largos que los del dataset ni cambios de precio (ver `pricing.json`).
