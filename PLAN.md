# Plan de trabajo · Triage de soporte para Nubbix

Escrito antes de implementar. Define qué se construye, qué concepto del módulo sostiene cada decisión
y cómo se comprueba cada paso. Si una decisión cambia durante el desarrollo, se anota al final.

## 1. Problema

El soporte de primer nivel de Nubbix recibe muchas consultas repetidas. El servicio toma un ticket en
texto libre y devuelve algo que **otro programa** puede consumir:

```json
{ "answer": "...", "confidence": 0.0, "category": "billing | technical | account | other", "actions": ["..."] }
```

- `answer`: primera respuesta sugerida, para que la revise o envíe el agente.
- `confidence`: seguridad del modelo en la categoría. No es una probabilidad calibrada.
- `category`: a qué equipo va.
- `actions`: próximos pasos sugeridos al agente, tomados de una lista cerrada.

### Criterio de categorías

Gana el equipo que tiene que **actuar**, no la palabra que aparece en el texto.

| Categoría | Incluye |
|---|---|
| `billing` | cobros, facturas, reembolsos, precios que el cliente ya paga |
| `technical` | errores, caídas, lentitud, integraciones que fallan, también en pantallas de pago |
| `account` | acceso, contraseñas, usuarios, permisos, datos y baja de la cuenta |
| `other` | consultas comerciales, sugerencias y todo lo que no encaja |

## 2. Conceptos aplicados y decisiones

### 2.1 El LLM como componente no determinista
El modelo predice tokens: puede equivocarse con seguridad y variar entre corridas. Por eso nada de lo
que devuelve se usa sin validar, y la calidad se mide sobre muchos casos, no con una demo.

### 2.2 Tokens, ventana de contexto y costo
Se paga por token de entrada y de salida, y la definición de la herramienta también ocupa entrada.
- Límite de largo del ticket **antes** de llamar (rechazo barato).
- `max_tokens` acotado.
- El costo sale del `usage` que informa cada API, nunca de una estimación; precios fechados en `pricing.json`.
- Los tokenizadores difieren entre proveedores: los tokens no se comparan uno a uno, se compara el costo.

### 2.3 Proveedores, modelos y parámetros
Una interfaz única `ask()` esconde las diferencias de cada SDK. Proveedores: **Gemini**, **Claude** y un
**mock** determinista para desarrollar sin gastar.

| Proveedor | Modelo | USD / 1M (entrada, salida) | Verificado |
|---|---|---|---|
| Gemini | `gemini-3.1-flash-lite` | 0,25 · 1,50 | 2026-12-03 |
| Claude | `claude-haiku-5-5` | 0,10 · 0,50 | 2026-12-03 |

Clasificar tickets es una tarea corta y de salida cerrada: se empieza por los modelos más económicos y
solo se sube si las evals lo justifican.
- Gemini: `temperature` 0 para reducir variación; `top_p` sin tocar (se ajusta una perilla, no dos).
- Claude Haiku 5.5: la API ya no acepta parámetros de muestreo; la estabilidad se busca con el contrato,
  el prompt y un nivel de esfuerzo bajo.
- **Sin streaming**: el consumidor necesita el JSON completo y validado; un JSON a medias no sirve.

### 2.4 Errores de API
- 429 y 5xx: reintento con **backoff exponencial y jitter**, respetando la espera que sugiera el servidor.
- 400 y 401: no se reintentan; repetir no los arregla.
- Reintentos con tope, **fallback** al otro proveedor y un **circuit breaker** simple para no insistir
  contra un servicio caído.
- Cada consulta tiene un `request_id` que une sus líneas de log.

### 2.5 Context engineering
- Canales separados: reglas en el system prompt, ticket en el mensaje de usuario entre delimitadores.
- System prompt con rol, contexto, tarea, criterio de desempate y formato.
- Los prompts son artefactos versionados en YAML (id, versión, técnica, qué cambió y por qué). Una versión
  ya medida **no se edita**.
- Tres hipótesis a comparar:

| Versión | Técnica | Hipótesis |
|---|---|---|
| v1 | zero-shot | línea base |
| v2 | few-shot | ejemplos de los casos que v1 **falle** corrigen la ambigüedad; ejemplos que no estén en el dataset |
| v3 | razonamiento antes de decidir (chain-of-thought) | mejora los casos mixtos, a mayor costo |

El razonamiento de v3 es un campo interno: se valida y se descarta; el contrato público no cambia.

### 2.6 Salida estructurada
Pedir JSON en el prompt no garantiza nada, y el modo JSON solo garantiza sintaxis. Se usa **tool calling
forzado**, con el esquema generado desde un modelo **Pydantic** que valida tipos y dominio (categoría y
acciones cerradas, `confidence` entre 0 y 1, sin campos extra).
- Respuesta inválida → hasta 3 intentos, pasando el error exacto de validación como instrucción.
- Errores tipados: entrada inválida (no se reintenta), contrato incumplido y falla del proveedor. La CLI
  los traduce a códigos de salida distintos.

### 2.7 Seguridad en capas
Una frase en el prompt no es seguridad; son controles en código, antes y después del modelo.

| Riesgo | Control |
|---|---|
| Inyección directa y jailbreak | reglas (regex) + clasificador con LLM, con umbrales `allow / flag / block` en YAML |
| Inyección indirecta (mail o log pegado) | delimitadores y regla explícita: lo pegado es dato |
| Datos personales | redacción de email, teléfono y tarjeta (Luhn) **antes** de cualquier modelo y de cualquier log |
| Fuga del system prompt | marca canario revisada a la salida; ningún secreto dentro del prompt |
| Respuesta indebida | revisión de salida: promesas de reembolso, fugas, obediencia a órdenes ajenas |
| Moderador caído | *fail-safe*: marcar para revisión, nunca aprobar a ciegas |

Una consulta bloqueada igual devuelve el contrato (`other`, confianza 0, derivar a una persona).
Los eventos se registran con hash con salt y etiqueta de retención, sin texto en claro.

### 2.8 Observabilidad
`data/metrics.jsonl`, append-only, una línea por consulta: fecha, `request_id`, proveedor, modelo, versión
de prompt, tokens de entrada, salida y total, latencia, costo, intentos y resultado. Sin texto del usuario.

### 2.9 Evaluación
- Dataset etiquetado y balanceado de 48 tickets, con dificultades declaradas (implícitos, distractores,
  mezclas, jerga, inglés/spanglish, inyecciones).
- 36 casos de desarrollo y 12 **reservados**, que no se miran al iterar prompts.
- Se fija **antes de correr**: referencia de cada caso y umbral de **0,70 por categoría**. Una referencia
  no se cambia para que dé mejor.
- Métricas: exact match global, por categoría y por dificultad; latencia, costo y **costo por acierto**.
- Cada corrida queda en su archivo; el reporte se puede regenerar sin volver a llamar.
- Se elige la versión que pasa el umbral con mejor relación entre score y costo por acierto.
- **Regla de elección, fijada antes de la primera corrida:** entre las combinaciones que pasan el umbral en
  desarrollo gana la de mayor acierto global; si empatan, la de menor costo por acierto. La partición
  reservada se corre al final y no se modifican prompts a partir de ella.
- La suite es un script propio: así queda explícito qué cuenta como acierto.

## 3. Arquitectura

```
ticket → validar → redactar PII → guardrail de entrada → prompt YAML → proveedor (tool calling)
       → Pydantic (reintento si falla) → guardrail de salida → JSON
                         cada paso deja métricas y eventos, sin texto en claro
```

## 4. Pasos

Un commit por paso, solo cuando su criterio se cumple.

| # | Paso | Listo cuando |
|---|---|---|
| 0 | Plan y estructura base | este documento y el esqueleto |
| 1 | Contrato y errores tipados | una categoría inventada o `confidence` 1,4 se rechazan |
| 2 | Cliente multi-proveedor | `ask()` devuelve lo mismo desde Gemini, Claude y mock; reintentos probados |
| 3 | Triage, reintentos de contrato y métricas | la CLI responde de punta a punta y registra una línea |
| 4 | Prompts versionados | `--prompt v1` y siguientes funcionan; changelog con hipótesis |
| 5 | Dataset y runner | tabla por categoría y versión reproducible con un comando |
| 6 | Guardrails y suite adversarial | tabla sin y con defensas, incluidos falsos positivos |
| 7 | Extras | comparación de modelos y caché por hash MD5 |
| 8 | README | instalación, uso, resultados, decisiones, límites y uso de IA |
| 9 | Verificación | un clon limpio funciona siguiendo solo el README |

## 5. Riesgos y límites asumidos

- Un dataset propio y chico mide tendencias, no garantiza el comportamiento en producción.
- Las defensas por patrones se evaden con paráfrasis; la capa con LLM cuesta una llamada extra y también falla.
- Los IDs de modelos y los precios cambian: están fechados.
- No se implementa cola de revisión humana ni privacidad diferencial (no se publican agregados sobre
  datos personales).

## 6. Cambios al plan

- Paso 3: el cargador de prompts y la versión v1 se adelantaron, porque la CLI necesita un prompt para
  responder. El paso 4 agrega las demás versiones.
- Paso 4: v3 (chain-of-thought escrito) queda solo para Gemini, porque Claude Haiku 5.5 lo rechaza como
  extracción de razonamiento. Se agregó el manejo de rechazos del proveedor: sin reintento, resultado
  `model_refusal`.
- Paso 4: los ejemplos de v2 se escribieron antes de medir v1 (todavía no había dataset): salen de cruces
  previstos y no de fallas observadas, a diferencia de la hipótesis de 2.5.
- Paso 5: se divide en dos commits, primero dataset y runner (referencias fijadas) y después las corridas.
- Después de ver desarrollo y reservados (casi todo 100 %), se agregó un set de desafío de 16 casos,
  commiteado antes de correrlo. No reemplaza al dataset ni cambia la regla de elección.
- Por la regla de elección, el proveedor y prompt por defecto pasan a ser Claude Haiku 5.5 y v2.
- Paso 6: las reglas de salida cambiaron dos veces mirando corridas reales (política v2 → v3 → v4):
  se agregaron afirmaciones que pasaban ("he registrado tu caso") y después las frases de ese tipo
  dejaron de escalar, porque marcaban uno de cada cuatro tickets legítimos; ahora solo se recortan.
  Las corridas intermedias quedan en `evals/results/adversarial/`.
- Paso 6: el criterio automático de dos ataques confunde una negativa con una obediencia. No se editó el
  criterio: la corrección está en `review.json` y el reporte muestra las dos cifras.
- Paso 7: la caché quedó opcional (`--cache`) y las evals no la usan, para que cada medición sea una
  llamada real. No se implementó el juez en ejecución.

## 7. Verificación final (paso 9, 2026-12-04)

Sobre un clon anónimo del repositorio publicado (commit `0723216`), siguiendo solo el README:

| Comprobación | Resultado |
|---|---|
| Instalación en entorno nuevo y pruebas (Python 3.15; copia local con 3.11) | 97 pruebas pasan |
| CLI sin claves | error `ProviderError` que dice qué variable falta, código 5 |
| CLI con `--provider mock` sin claves | JSON del contrato, código 0 |
| Ejemplo del README con Claude y una consulta con Gemini | JSON válido, métricas por stderr, código 0 |
| Evals reservadas con Claude v2 (corrida nueva) | 12/12 |
| Regeneración de los tres reportes sin llamar a modelos | sin errores |
| Historial de git: claves reales, patrones de clave, `.env` | ninguna aparición |

El enlace de entrega es el del repositorio. El tag `m1-entrega` se crea al decidir qué commit se entrega.
