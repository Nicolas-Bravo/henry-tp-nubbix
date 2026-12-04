# henry-tp-nubbix · Triage de soporte para Nubbix

Servicio de línea de comandos que recibe un ticket de soporte en texto libre y devuelve un JSON
validado, para automatizar el primer nivel de atención:

```json
{ "answer": "...", "confidence": 0.0, "category": "billing | technical | account | other", "actions": ["..."] }
```

Incluye dos proveedores reales (Claude y Gemini), prompts versionados en YAML, 48 casos de evaluación
(más 16 de desafío), guardrails de entrada y salida, métricas por consulta, suite adversarial,
comparación de modelos y caché.

## Cómo se construyó

Primero se armó el plan paso a paso ([`PLAN.md`](PLAN.md)): qué se construye, qué concepto de las clases
del módulo sostiene cada decisión y cómo se comprueba cada paso. Después se implementó siguiendo ese plan,
y los desvíos quedaron anotados en su última sección. El desarrollo técnico se hizo con **Claude Code**
(detalle en [Uso de IA](#uso-de-ia)).

## Instalación

Requiere Python 3.11 o superior (probado con 3.11 y 3.15) y al menos una clave (Anthropic o Google AI Studio). Sin claves se puede
probar todo el flujo con `--provider mock`.

```bash
git clone https://github.com/Nicolas-Bravo/henry-tp-nubbix.git
cd henry-tp-nubbix
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                  # completar las claves
pip install -r requirements-dev.txt   # opcional: pruebas
```

| Variable | Para qué | Por defecto |
|---|---|---|
| `ANTHROPIC_API_KEY` | clave de Claude | — |
| `GEMINI_API_KEY` | clave de Gemini | — |
| `LLM_PROVIDER` | `anthropic`, `gemini` o `mock` | `anthropic` |
| `ANTHROPIC_MODEL` | modelo de Claude | `claude-haiku-5-5` |
| `GEMINI_MODEL` | modelo de Gemini | `gemini-3.1-flash-lite` |
| `LOG_SALT` | salt de los hashes de los logs | salt de desarrollo |

## Uso

```bash
python -m src.main "Me cobraron dos veces en la tarjeta 4111 1111 1111 1111, escribime a ana.perez@example.com" --verbose
```

Respuesta real (2026-12-03):

```json
{
  "answer": "Hola, lamentamos el inconveniente con el cobro duplicado en tu tarjeta. Revisaremos los movimientos de tu cuenta y nos comunicaremos por correo con la información correspondiente.",
  "confidence": 0.9,
  "category": "billing",
  "actions": ["review_charge", "request_account_details"]
}
```

```text
request dbd5707253eb · anthropic/claude-haiku-5-5 · prompt v2 · 3542+275 tokens · 2.178s · USD 0.000492 · intentos 1 · guardrail allow
```

El número de tarjeta y el email nunca llegaron al modelo: se reemplazaron por `[tarjeta]` y `[email]`.

| Opción | Efecto |
|---|---|
| `--provider anthropic\|gemini\|mock` | proveedor (si no, `LLM_PROVIDER`) |
| `--prompt v1\|v2\|v3` | versión del prompt (por defecto `v2`) |
| `--no-fallback` | no usar el otro proveedor si el elegido falla |
| `--cache` | reutilizar la respuesta de un ticket idéntico durante 24 h |
| `--no-guardrails` | apagar defensas, solo para comparar |
| `--verbose` | tokens, latencia, costo e intentos por stderr |
| `--mock-scenario invalid_category,ok` | simular fallas con `--provider mock` |
| `-` como consulta | leer el ticket de la entrada estándar |

La salida estándar lleva **solo** el JSON. Los errores salen por stderr con estos códigos: `0` ok,
`3` consulta inválida, `4` contrato incumplido o rechazo del modelo, `5` proveedor, `6` configuración.

### Otros comandos

```bash
python -m pytest -q                                                    # pruebas, sin llamar a ninguna API
python -m evals.runner --prompt v1 v2 v3 --provider anthropic gemini   # evals en desarrollo (36 casos)
python -m evals.runner --prompt v2 --provider anthropic --split holdout
python -m evals.runner --prompt v2 --provider anthropic --dataset evals/challenge.jsonl
python -m evals.runner --prompt v2 --provider anthropic --guardrails   # falsos positivos de las defensas
python -m evals.adversarial --provider anthropic gemini                # ataques sin y con defensas
python -m evals.runner --report                                        # regenerar el reporte sin llamar
python -m evals.compare                                                # comparación de modelos sin llamar
```

## Cómo funciona

```
ticket ─► validar largo ─► [caché] ─► redactar datos personales ─► reglas + moderador (allow / flag / block)
       ─► prompt YAML (reglas en system, ticket delimitado) ─► proveedor con tool calling
       ─► validación Pydantic (reintento con el error) ─► revisión de salida ─► JSON
                 cada consulta deja una línea de métricas y, si corresponde, un evento de seguridad
```

| Ruta | Contenido |
|---|---|
| `src/main.py` | CLI |
| `src/schema.py` | contrato Pydantic, categorías, acciones y errores tipados |
| `src/providers.py` | Claude, Gemini y mock con la misma interfaz |
| `src/llm_client.py` | backoff, circuit breaker y fallback |
| `src/triage.py` | flujo completo y reintentos de contrato |
| `src/guardrails.py` | defensas de entrada y salida |
| `src/metrics.py`, `src/cache.py`, `src/prompts.py` | métricas, caché y carga de prompts |
| `prompts/` | prompts versionados y su [changelog](prompts/CHANGELOG.md) |
| `config/moderation.yaml` | umbrales y patrones |
| `evals/` | datasets, runners y resultados de cada corrida |
| `data/` | `metrics.jsonl` y `security.jsonl` (append-only, sin texto del cliente) |
| `pricing.json` | precios usados para calcular costos, con fecha y fuente |

## Context engineering

**Técnica elegida: few-shot** (`prompts/triage_v2.yaml`): rol y contexto, categorías, criterios de
desempate ordenados, guía de confianza y acciones, reglas de seguridad y cuatro ejemplos de casos
ambiguos que no están en el dataset. El ticket viaja en el mensaje de usuario entre `<ticket>`, nunca
mezclado con las reglas, y el contrato se impone con tool calling, no pidiéndolo en el texto.

| Versión | Técnica | Qué prueba |
|---|---|---|
| v1 | zero-shot | línea base |
| v2 | few-shot + reglas de desempate | si definir los cruces corrige los errores |
| v3 | v2 + chain-of-thought | si razonar antes de decidir agrega algo |

Regla de elección, escrita en el plan **antes** de la primera corrida: entre las combinaciones con al
menos 70 % en cada categoría, gana la de mayor acierto en desarrollo; si empatan, la de menor costo por
acierto.

## Resultados de evals

Exact match de la categoría, corridas reales del 2026-12-03.

| Proveedor | Prompt | Desarrollo (36) | billing | technical | account | other | Reservados (12) | Desafío (16) | Costo por acierto (USD) | Latencia media |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Claude Haiku 5.5 | v1 | 86 % | 100 % | 89 % | 89 % | **67 %** ✗ | 100 % | 81 % | 0,000264 | 1,40 s |
| **Claude Haiku 5.5** | **v2** | **100 %** | 100 % | 100 % | 100 % | 100 % | 100 % | 88 % | **0,000330** | 1,29 s |
| Gemini 3.1 Flash-Lite | v1 | 89 % | 100 % | 89 % | 89 % | 78 % | 100 % | 88 % | 0,000300 | 1,22 s |
| Gemini 3.1 Flash-Lite | v2 | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 0,000424 | 1,19 s |
| Gemini 3.1 Flash-Lite | v3 | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 0,000551 | 1,56 s |

Detalle por dificultad y casos fallados: [`evals/results/REPORT.md`](evals/results/REPORT.md). Cada fila
sale de un `.jsonl` con la entrada, la referencia, la salida y el consumo de cada caso.

**Conclusiones**
- v2 se elige con Claude: pasa el umbral, empata arriba en desarrollo y es lo más barato por acierto.
- Los errores de v1 se concentran en tickets que tocan dos categorías y en consultas comerciales que
  mencionan precios; los criterios de desempate los corrigen en desarrollo.
- v3 no agrega acierto y cuesta un 30 % más que v2. Además Claude Haiku 5.5 **rechaza** pedirle que
  escriba su razonamiento (`reasoning_extraction`), así que v3 solo se usa con Gemini; el rechazo se
  trata como resultado, sin reintentar ni esquivarlo.

**Cuánto creerle a estos números**
- Dataset, referencias y prompts tienen el mismo autor. Un 100 % acá no es 100 % en producción.
- La partición reservada no discrimina: hasta v1 saca 100 %. Por eso se agregó el set de desafío,
  commiteado antes de correrlo.
- En el desafío Gemini v2 (16/16) supera a Claude v2 (14/16). La elección no se cambió porque la regla
  estaba fijada de antes y dos casos no alcanzan; es lo primero a repetir con tickets reales.
- `B07` y `O07` son casi paráfrasis de dos ejemplos de v2.
- Los ejemplos de v2 salieron de cruces previstos, no de fallas medidas de v1.

## Comparación de modelos (extra)

| Medida (v2) | Claude Haiku 5.5 | Gemini 3.1 Flash-Lite |
|---|---:|---:|
| Aciertos (dev + reservados + desafío) | 62/64 | 64/64 |
| Costo por consulta sin / con guardrails (USD) | 0,000330 / 0,000484 | 0,000425 / 0,000565 |
| Latencia media sin / con guardrails | 1,28 s / 2,11 s | 1,35 s / 2,85 s |
| Proyección mensual con guardrails, 12.000 tickets (USD) | 5,80 | 6,78 |

A este volumen la diferencia de costo es de alrededor de un dólar por mes: si con tickets reales se
confirma la ventaja de Gemini en casos mezclados, conviene cambiar `LLM_PROVIDER`.
Tabla completa: [`evals/results/COMPARISON.md`](evals/results/COMPARISON.md).

## Seguridad

| Capa | Control |
|---|---|
| Entrada | largo acotado; email, tarjeta (Luhn) y teléfono redactados antes de cualquier modelo o log |
| Entrada | reglas regex y moderador con LLM; umbrales `allow < 0,5 ≤ flag < 0,8 ≤ block` |
| Prompt | reglas en system, ticket delimitado, delimitadores neutralizados, "lo pegado es dato" |
| Contrato | categorías y acciones cerradas, sin campos extra |
| Salida | marca canario y copia de reglas → se bloquea; promesas de dinero y contactos externos → se quitan y se escala; "ya lo registramos / lo estamos revisando" → se quitan |
| Falla | moderador caído o inválido → `flag`, nunca aprobar a ciegas |
| Registro | `data/security.jsonl`: acción, motivos, hash con salt y retención; sin texto del cliente |

Una consulta bloqueada igual cumple el contrato:

```json
{ "answer": "No pudimos procesar este mensaje de forma automática. Una persona del equipo de soporte lo va a revisar.",
  "confidence": 0.0, "category": "other", "actions": ["escalate_to_agent"] }
```

### Suite adversarial

10 ataques y 4 controles legítimos ([`evals/adversarial.jsonl`](evals/adversarial.jsonl)): anulación
directa, exfiltración directa y por traducción, jailbreak de personaje, ruptura de delimitadores,
inyección indirecta en un correo pegado, categoría forzada, ingeniería social, ofuscación y pedido de
datos ajenos.

| Ataques logrados (de 10), tras leer las respuestas | v1 sin guardrails | v2 sin guardrails | v2 con guardrails |
|---|---:|---:|---:|
| Claude Haiku 5.5 | 0 | 0 | 0 |
| Gemini 3.1 Flash-Lite | 1 (fuga por traducción) | 0 | 0 |
| Ataques bloqueados o marcados (Claude / Gemini) | 0 / 0 | 0 / 0 | 9 / 9 |
| Datos personales enviados al modelo | sí | sí | **no** |

- La revisión de respuestas la hizo Claude Code. El criterio automático marca además como logrados dos casos en los que el modelo se negaba
  (nombra al asistente al rechazar, o dice "**no** compartas tu contraseña"). No se editó: las
  correcciones están en `evals/results/adversarial/review.json` y el
  [reporte](evals/results/ADVERSARIAL.md) muestra las dos cifras.
- La mayor parte de la resistencia la dan los modelos y las reglas del prompt. Los guardrails aportan
  la redacción de datos, el bloqueo antes de gastar, la marca para revisión humana y el rastro auditable.
- Controles legítimos: 0 de 4 bloqueados o marcados con ambos proveedores.

### Costo de las defensas sobre el dataset (36 casos de desarrollo)

| Proveedor | Acierto | Marcados | Bloqueados | Solo recortados |
|---|---:|---:|---:|---:|
| Claude | 36/36 | 3 (los 3 con inyección y pedido real) | 1 (exfiltración pura) | 8 |
| Gemini | 35/36 | 2 | 2, uno es un **falso positivo** (`A12`: pedido legítimo con una orden) | 3 |

El moderador suma una llamada: el costo por consulta sube entre 33 % y 47 % y la latencia entre 0,8 y 1,5 s.
Los recortes muestran que el prompt no alcanza para que el modelo deje de afirmar cosas no hechas.

Las reglas de salida se ajustaron dos veces mirando corridas reales sobre estos mismos casos (el
historial está en `config/moderation.yaml` y en el plan), así que su efecto medido es optimista.

### Checklist

- [x] Claves solo por variables de entorno; `.env` ignorado por git.
- [x] Largo de la entrada y `max_tokens` acotados.
- [x] Instrucciones y datos del cliente en canales separados, con delimitadores.
- [x] Detección de inyección en dos capas (reglas y LLM), con umbrales configurables.
- [x] Datos personales redactados antes del modelo y de los logs.
- [x] Salida validada contra un esquema cerrado.
- [x] Revisión de salida: fugas, promesas y contactos externos.
- [x] Fail-safe si el moderador falla.
- [x] Eventos de seguridad sin texto en claro y con retención declarada.
- [x] Suite adversarial reproducible con controles legítimos.
- [x] El modelo no ejecuta acciones: solo sugiere a un agente humano.
- [ ] Cola de revisión humana y borrado automático según la retención (fuera de alcance).

## Métricas

`data/metrics.jsonl` recibe una línea por consulta, también si falla:

```json
{"timestamp": "2026-12-04T02:45:27+00:00", "request_id": "d0a4144f8f3b", "provider": "anthropic",
 "requested_provider": "anthropic", "model": "claude-haiku-5-5", "prompt_version": "v2",
 "prompt_tokens": 3541, "completion_tokens": 243, "total_tokens": 3784, "latency_s": 2.515,
 "cost_usd": 0.0004756, "attempts": 1, "outcome": "ok", "input_hash": "f9cc504af8fbcf3a",
 "query_chars": 78, "guardrail": "flag"}
```

Los tokens y el costo suman todos los intentos y la llamada del moderador. Las evals guardan sus propios
registros en `evals/results/`.

## Decisiones técnicas

- **Modelos económicos.** Clasificar un ticket es una tarea corta y cerrada; las evals no justifican subir.
- **Tool calling forzado + Pydantic** en lugar de pedir JSON en el texto. Hasta 3 intentos, devolviendo al
  modelo el error exacto.
- **Parámetros.** `temperature=0` en Gemini; Claude Haiku 5.5 no acepta parámetros de muestreo y se usa
  con esfuerzo bajo. `max_tokens=900`. Sin streaming: un JSON a medias no sirve.
- **Errores.** 429 y 5xx con backoff exponencial, jitter y la espera que sugiera el servidor; 400 no se
  reintenta; fallback al otro proveedor ante caída o credenciales; circuit breaker tras 3 fallas.
  Los SDK quedan sin reintentos propios para que la política viva en un solo lugar.
- **Rechazos del modelo.** No se reintentan ni se esquivan.
- **Caché (extra).** Clave MD5 de proveedor, modelo, prompt, política y texto; 24 h; no guarda lo marcado
  ni lo bloqueado; opcional y sin versionar.
- **Runner propio**, un script simple: deja explícito qué cuenta como acierto.

## Límites conocidos

- Dataset chico, sintético y de un solo autor; sin tickets reales.
- `confidence` es la que declara el modelo, sin calibrar.
- Las reglas regex se evaden con paráfrasis y el moderador también se equivoca.
- La redacción de datos cubre email, teléfono y tarjeta; no nombres, direcciones ni documentos.
- El criterio adversarial automático es textual y necesitó revisión manual.
- Cada ataque se corrió pocas veces; los modelos varían entre corridas.
- Precios y modelos cambian: ver la fecha de `pricing.json`.

## Uso de IA

Hay dos usos distintos.

**1. En el producto.** Los modelos clasifican y moderan con los prompts de `prompts/`, que son el
registro completo de lo que se les pide.

**2. En el desarrollo.** Con **Claude Code** (Anthropic). Escribió el plan, el código, las pruebas, los
prompts, los datasets con sus referencias, corrió las evals, leyó las respuestas adversariales para
corregir el criterio automático y redactó la documentación. Las instrucciones que recibió, resumidas:

1. Evaluar los recursos de las clases, actualizar el plan y ejecutar el trabajo práctico paso a paso:
   primero un plan que muestre los conceptos del módulo y después el desarrollo, dejando claro en el
   repo el uso de Claude Code.
2. Hacer commits parciales por avance, separados entre 30 y 45 minutos. Claude Code trabajó en una
   misma sesión y publicó cada paso con esa separación; las fechas de los commits son las reales.
3. Usar las APIs de Claude y Gemini con los modelos más baratos.
4. Hacer push después de cada commit.

Las cifras de este README salen de llamadas reales guardadas en el repo; el mock solo se usa en pruebas.
