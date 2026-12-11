# Políticas de reclamos

Las reglas que decide el validador para cada acción que propone el LLM, tal como están en el código (`src/politicas/`). Si una regla cambia en el código, se actualiza acá.

## Cómo leer un resultado

Cada regla devuelve un `Resultado` (`src/politicas/resultado.py`) con un `politica_id` que dice qué regla decidió:

```
POL-01 . T2
  │      │└─ número de regla
  │      └── T = reembolso total, P = parcial, R = reenvío, F = vendedor, D = respuesta, C = cierre
  └──────── política (01 reembolso, 02 reenvío, 03 vendedor, 04 respuesta, 05 escalar, 06 cerrar)
```

La decisión define la ruta, salvo en los rechazos:

| Decisión | Ruta | Qué pasa |
|---|---|---|
| `permitida` | `registrar` | Se registra sin aprobación. Excepción: si el caso ya pasa por una persona, la respuesta al cliente también (ver Revisión humana). |
| `requiere_aprobacion` | `aprobar` | Lo aprueba una persona (acciones con costo). |
| `rechazada` | `rechazar` | Error que el LLM puede corregir: recibe el `motivo` y propone de nuevo. |
| `rechazada` (`escalar=True`) | `escalar` | Reintentar no lo arregla (contradicción, tope): va a una persona. |
| `informacion_insuficiente` | `escalar` | Faltan datos: va a una persona. |

## Orden de evaluación

`validar_accion` (`src/politicas/validador.py`) corta en el primer control que falla:

1. **VAL-01**: la acción existe (`ACCIONES`).
2. **VAL-02**: la ficha está bien completada (Pydantic: tipos, valores permitidos, largos, sin campos extra).
3. **G-02**: si la reseña no tiene pedidos, solo se puede responder o escalar.
4. La política de la acción (abajo). Una acción sin política asignada es un error de programación (`ValueError`).

Después, `validar_caso` aplica las reglas entre acciones del mismo caso (R3).

## Definiciones

`src/politicas/reglas.py`. Todas se evalúan a la fecha de la reseña (`as_of`): el contexto ya oculta los datos posteriores, salvo el estado del pedido (ver Limitaciones).

| Término | Definición |
|---|---|
| Entregado | Tiene fecha de entrega. |
| Anulado | Estado `canceled` o `unavailable`. |
| Vencido | No entregado, no anulado y la fecha estimada ya pasó. |
| Días de atraso | Días entre la fecha estimada y `as_of`, solo si está vencido; si no, 0. |
| Pago verificable | Hay un total de pagos registrado y es mayor que cero. |

## Parámetros

`src/politicas/parametros.py`. Se cambian ahí y en ningún otro lado.

| Parámetro | Valor | Uso |
|---|---|---|
| `DIAS_ATRASO_REEMBOLSO` | 7 | Atraso mínimo para reembolso total o reenvío por pedido perdido. |
| `TOPE_REEMBOLSO` | R$ 1000 | Por encima, decide una persona (reembolso y reenvío). |
| `FLETE_EN_TOTAL` | `True` | El reembolso total devuelve el flete. |
| `FLETE_EN_PARCIAL` | `False` | El reembolso parcial no devuelve el flete. |
| `MIN_MUESTRA_FLAG` | 20 | Datos mínimos para señalar a un vendedor. |
| `MULTIPLO_TASA_FLAG` | 2.0 | Cuántas veces peor que la plataforma tiene que ser el vendedor. |
| `LARGO_MAX_RESPUESTA` | 1000 | Caracteres máximos de la respuesta al cliente. |
| `MAX_REINTENTOS` | 2 | Correcciones del LLM antes de escalar el caso (G-05): hasta 3 propuestas en total. |

## Reglas generales

| Regla | Condición | Resultado |
|---|---|---|
| G-01 | El pedido, los ítems o el vendedor no pertenecen al caso. | `rechazada` |
| G-02 | La reseña no tiene pedidos y la acción no es responder ni escalar. | `informacion_insuficiente` |
| G-04 | La misma acción ya se registró para el caso. | **Pendiente**: requiere que el agente escriba en `app.actions`. |
| G-05 | El LLM agotó `MAX_REINTENTOS` correcciones y todavía hay rechazos (ruta `rechazar`) o no propuso nada. | El caso completo se escala a una persona, con el historial de rechazos (`escalar_caso`). |
| SIN_PROPUESTAS | El LLM no propuso ninguna acción. | Cuenta como rechazo: el LLM recibe el aviso y vuelve a proponer. |

## POL-01 · `issue_refund`

`src/politicas/reembolso.py`. El monto lo calcula el sistema; el LLM no lo propone.

### Total

| Regla | Condición | Resultado |
|---|---|---|
| T4 | Tiene `item_ids` (un total no lleva ítems). | `rechazada` |
| T3 | El pedido figura entregado y el cliente dice que no lo recibió. | `rechazada`, escala |
| T3 | El pedido figura entregado (cualquier otro reclamo). | `rechazada`: proponer un parcial |
| T2 | No hay pago verificable. | `informacion_insuficiente` |
| T1 | El pedido está anulado, o el reclamo es `no_recibido`/`demora` con atraso ≥ 7 días. | Pasa al tope |
| T1 | Cualquier otro caso. | `rechazada`: corresponde una respuesta de seguimiento |

Monto: el total pagado (incluye flete).

### Parcial

| Regla | Condición | Resultado |
|---|---|---|
| P1 | El reclamo no es `faltan_items`, `danado` ni `producto_incorrecto`. | `rechazada` |
| P2 | El pedido no figura entregado. | `rechazada`, escala |
| P2 | El pedido no tiene ítems registrados. | `informacion_insuficiente` |
| P3 | `item_ids` vacío. | `rechazada` |
| G-01 | Algún ítem no pertenece al pedido. | `rechazada` |
| P4 | Faltan ítems en un pedido de un solo ítem. | `rechazada`, escala |
| P4 | Faltan todos los ítems (el pedido no llegó). | `rechazada` |
| P5 | No hay pago verificable (mismo control que T2). | `informacion_insuficiente` |

Monto: el precio de los ítems elegidos (sin flete).

### Tope (TOPE)

Monto > R$ 1000: `rechazada`, escala. Si no: `requiere_aprobacion` con el monto calculado.

## POL-02 · `reship_items`

`src/politicas/reenvio.py`.

| Regla | Condición | Resultado |
|---|---|---|
| R4 | El pedido está anulado. | `rechazada`: proponer un reembolso total |
| R2 | El pedido no tiene ítems registrados. | `informacion_insuficiente` |
| G-01 | Algún ítem no pertenece al pedido. | `rechazada` |
| R1 | `danado`, `producto_incorrecto` o `faltan_items`, con el pedido no entregado. | `rechazada`, escala |
| R1 | `faltan_items` en un pedido de un solo ítem. | `rechazada`, escala |
| R1 | `faltan_items` con todos los ítems elegidos. | `rechazada` |
| R1 | `no_recibido` con el pedido entregado. | `rechazada`, escala |
| R1 | `no_recibido` con atraso < 7 días. | `rechazada`: respuesta de seguimiento |
| R1 | `no_recibido` sin elegir todos los ítems (un pedido perdido se reenvía completo). | `rechazada` |
| R1 | Cualquier otro tipo de reclamo. | `rechazada` |
| TOPE | Costo > R$ 1000. | `rechazada`, escala |
| — | Todo lo anterior se cumple. | `requiere_aprobacion` (y verificación de stock) |
| R3 | Un ítem del reenvío ya tiene un reembolso propuesto en el mismo caso. | `rechazada` |

Costo: precio más flete de cada ítem.

R3 está en `validador.py` (`validar_caso`) porque necesita ver todas las propuestas del caso. Un reembolso cuenta si no fue rechazado: uno pendiente de aprobación o escalado se puede terminar pagando, así que también bloquea el reenvío.

## POL-03 · `flag_seller`

`src/politicas/vendedor.py`. Alerta interna; no tiene costo, pero requiere revisión.

| Regla | Condición | Resultado |
|---|---|---|
| F1 | El caso no tiene vendedores identificables. | `rechazada` |
| G-01 | El vendedor no participa en el caso. | `rechazada` |
| F2 | Muestra < 20 o sin tasa del vendedor. | `rechazada` |
| F2 | No hay tasa de la plataforma. | `rechazada` |
| F2 | Tasa del vendedor < 2 × tasa de la plataforma. | `rechazada` |
| F2 | Todo lo anterior se cumple. | `requiere_aprobacion` |

Métrica (la elige el LLM): `atraso` (muestra = pedidos entregados + vencidos) o `resenas_malas` (muestra = reseñas). Si el caso tiene varios vendedores, la evidencia lo marca para quien aprueba.

## POL-04 · `draft_customer_reply`

`src/politicas/sin_costo.py`. La respuesta es un borrador: la revisa una persona antes de enviarse.

| Regla | Condición | Resultado |
|---|---|---|
| D2 | Menciona un reembolso y no se propuso `issue_refund`. | `rechazada` |
| D2 | Menciona un reenvío y no se propuso `reship_items`. | `rechazada` |
| D2 | Menciona un reembolso o reenvío propuesto sin decir que está "em análise". | `rechazada` |
| D3 | Incluye un monto (`R$`, "reais") o una fecha o plazo (`dd/mm`, "5 dias", "dia 15"). | `rechazada` |
| — | Largo > 1000 caracteres. | Lo rechaza VAL-02 (Pydantic). |
| — | Todo lo anterior se cumple. | `permitida` |

D2 busca raíces y frases (`PALABRAS_REEMBOLSO`, `PALABRAS_REENVIO`): "estorn" cubre estorno, estornado, estornar. "Devolver o produto" no cuenta como reembolso (es el cliente devolviendo el ítem). Es una búsqueda de texto: una paráfrasis nueva puede pasar, y por eso la respuesta la revisa una persona. También bloquea frases inocentes ("seu dinheiro está protegido", "comprar outro produto"); es a propósito: un falso positivo cuesta un reintento del LLM, una promesa que se escapa le llega al cliente.

## POL-05 · `escalate_to_human`

Siempre `permitida`, con ruta `escalar`. El motivo y lo que hay que verificar los exige la ficha.

## POL-06 · `close_without_action`

| Regla | Condición | Resultado |
|---|---|---|
| C2 | Faltan pedidos o ítems. | `informacion_insuficiente` |
| C1 | Hay un pedido vencido sin entregar. | `rechazada` |
| C4 | También se propuso un reembolso, reenvío, señalamiento o escalamiento. | `rechazada` |
| — | Motivo `sin_texto_sin_incidencia` y la reseña tiene texto. | `rechazada` |
| — | Todo lo anterior se cumple. | `permitida` |

## Revisión humana

`src/agente/hitl.py`. Cuando un caso tiene tareas con ruta `aprobar` o `escalar`, el grafo se pausa y quien revisa recibe una hoja con esas tareas. **Si el caso ya pasa por una persona, la respuesta al cliente (`draft_customer_reply`) también va a la hoja**, aunque la política la haya permitido: puede mencionar algo que esa persona rechace o cambie.

| Ruta de la tarea | Decisiones |
|---|---|
| `aprobar` | aprobar, rechazar, modificar (si la acción tiene campos modificables) |
| `escalar` | rechazar, modificar (si la acción tiene campos modificables) |
| `registrar` (solo la respuesta al cliente) | aprobar, rechazar, modificar |

Quien revisa es el último nivel: no hay a quién derivarle un escalamiento.

- **Rechazar** no ejecuta la acción. Con `resuelto_por_fuera: true`, la persona indica que el caso necesita algo y se ocupa fuera del sistema; en ese caso el comentario es obligatorio. Sin la marca, el comentario es opcional.
- **Modificar** cambia solo cómo se resuelve, no sobre qué: `issue_refund` (`tipo_reembolso`, `item_ids`), `reship_items` (`item_ids`), `flag_seller` (`metrica`), `draft_customer_reply` (`texto_respuesta`). Lleva comentario obligatorio. Se guardan la propuesta y el resultado originales.
- **Las decisiones vuelven a pasar por la política.** Una modificación que no la cumple se devuelve con el motivo. Y si un rechazo o una modificación hace que otra propuesta deje de cumplirla (por ejemplo, una respuesta que menciona un reembolso rechazado, POL-04.D2), se vuelve a preguntar indicando cuál.
- Lo que la persona rechaza en la misma respuesta no cuenta para la política: se puede rechazar un reenvío y pasar ese ítem al reembolso.
- La política no controla el idioma de un texto modificado: tiene que estar en portugués.

## Limitaciones y temas abiertos

- **Pedidos anulados**: Olist no tiene fecha de anulación y el estado del pedido es el final, no el de `as_of`. Un pedido anulado después de la reseña figura anulado y T1 lo reembolsa (R4 también lo manda a reembolso). Documentado como limitación conocida (PR #10).
- **Reembolso o reenvío**: para ítems dañados o faltantes la política admite los dos, y no hay una regla de preferencia. Se define en el prompt del agente.
- **Códigos sin regla en el código**: D1 y C3 no aparecen en el código. D1 podría ser el largo máximo de la respuesta, que controla Pydantic (VAL-02); falta confirmarlo.
