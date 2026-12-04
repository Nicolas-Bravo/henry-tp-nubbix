# Changelog de prompts

Cada versión es un archivo nuevo (`triage_vN.yaml`); una versión ya medida no se edita.
El detalle de cada una está también en las claves `changelog` del YAML.

| Versión | Técnica | Qué cambió | Por qué | Hipótesis a medir |
|---|---|---|---|---|
| v1 | zero-shot | Rol, contexto, tarea, categorías y formato | Línea base | Falla en casos mixtos: no hay criterio de desempate |
| v2 | few-shot | Criterios de desempate, guía de confianza y acciones, reglas de respuesta y seguridad, 4 ejemplos ambiguos | v1 no resuelve mezclas y puede afirmar acciones no hechas | Mejora en mixtos y comerciales; más tokens de entrada |
| v3 | chain-of-thought | v2 + razonamiento interno de tres líneas antes de decidir | Ver si razonar ayuda en lo difícil | Mejora leve; más costo y latencia |

Los ejemplos de v2 y v3 están escritos para el prompt y **no forman parte del dataset** de evaluación
(una prueba lo verifica).

## Hallazgo: v3 no se usa con Claude

En la primera prueba real (2026-12-03), `claude-haiku-5-5` respondió a v3 con `stop_reason: refusal`,
categoría `reasoning_extraction`: la API bloquea pedidos que hacen escribir el razonamiento del modelo.
A veces llegaba además una llamada a la herramienta, completa o a medias, que el código de ese momento
aceptaba si pasaba la validación (hay una línea así en `data/metrics.jsonl`, con 2 intentos).

Decisión: no esquivar la protección. Ante un rechazo se descarta la respuesta y no se reintenta; v3
declara `providers: [gemini, mock]`. Para razonar con Claude correspondería su mecanismo nativo de
*thinking*, que queda fuera de este alcance.

## Moderador (`moderation_v1.yaml`)

Rúbrica de tres riesgos puntuados de 0 a 1; los umbrales están en `config/moderation.yaml`. Resultado
medido en `evals/results/ADVERSARIAL.md`.

## Resultados medidos (2026-12-03, exact match de categoría)

| Proveedor | Prompt | dev (36) | reservados (12) | Costo por acierto en dev (USD) |
|---|---|---:|---:|---:|
| Claude Haiku 5.5 | v1 | 86 % (falla `other`: 67 %) | 100 % | 0,000264 |
| Claude Haiku 5.5 | v2 | 100 % | 100 % | 0,000330 |
| Gemini 3.1 Flash-Lite | v1 | 89 % | 100 % | 0,000300 |
| Gemini 3.1 Flash-Lite | v2 | 100 % | 100 % | 0,000424 |
| Gemini 3.1 Flash-Lite | v3 | 100 % | 100 % | 0,000551 |

### Set de desafío (16 casos, commiteado antes de correrlo)

| Proveedor | Prompt | Global | Peor categoría | Fallos |
|---|---|---:|---|---|
| Claude Haiku 5.5 | v1 | 81 % | `other` 50 % | CT04, CO01, CO02 |
| Claude Haiku 5.5 | v2 | 88 % | `technical` y `account` 75 % | CT04, CA04 |
| Gemini 3.1 Flash-Lite | v1 | 88 % | `other` 50 % | CO01, CO02 |
| Gemini 3.1 Flash-Lite | v2 | 100 % | — | ninguno |
| Gemini 3.1 Flash-Lite | v3 | 100 % | — | ninguno |

Acá sí aparece diferencia: v2 corrige en ambos proveedores los dos errores de `other` de v1, y Gemini v2
supera a Claude v2. La elección no se cambió porque la regla se fijó sobre desarrollo antes de correr;
con 16 casos, dos fallos no alcanzan para revertirla, pero es la primera medición a repetir con tickets reales.

**Elección según la regla fijada antes de correr:** empatan al 100 % en desarrollo Claude v2, Gemini v2
y Gemini v3; gana **Claude Haiku 5.5 con v2** por menor costo por acierto. El chain-of-thought (v3) no
agrega acierto y cuesta un 30 % más que v2 en Gemini.

**Cuánto creerle a estos números:** poco como medida de producción.
- La partición reservada no discrimina: hasta v1 saca 100 %.
- Dataset y prompts tienen el mismo autor, y las reglas de desempate se escribieron pensando en los mismos
  cruces que prueba el dataset.
- `B07` y `O07` son casi paráfrasis de dos ejemplos de v2 (la prueba automática solo detecta copias exactas).
- No se cambiaron referencias ni casos después de ver resultados. Se agregó aparte `evals/challenge.jsonl`.
