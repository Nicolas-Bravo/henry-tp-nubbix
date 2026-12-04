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

Resultados medidos: ver `evals/results/` y el README.
