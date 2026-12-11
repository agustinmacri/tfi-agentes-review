# Política de reclamos

Estas son las reglas que aplica el validador (`src/politicas/`) a cada acción que propongas. Si una propuesta no las cumple, se rechaza y recibís el motivo para corregirla.

Los valores entre llaves dobles se completan desde `src/politicas/parametros.py` al cargar la skill: no los escribas a mano en ningún otro lado.

## Regla general

- Si `orders_missing` es `true`, solo podés proponer `draft_customer_reply` o `escalate_to_human`.
- El `order_id`, los `item_ids` y el `seller_id` tienen que ser del contexto del caso.

## issue_refund: reembolso total

Se admite si se cumple **todo** esto:

1. `item_ids` va vacío (si el problema es con ítems puntuales, es un parcial).
2. El pedido **no** figura entregado.
   - Si figura entregado y el cliente dice que no lo recibió, es una contradicción: escalá.
3. Hay un pago registrado. Si no, el caso va a una persona.
4. El pedido está anulado, **o** el reclamo es `no_recibido` o `demora` con **{{DIAS_ATRASO_REEMBOLSO}} días o más** de atraso a la fecha de la reseña.
   - Con menos atraso, corresponde una respuesta de seguimiento.

El monto lo calcula el sistema (el total pagado, que {{FLETE_EN_TOTAL}}).

## issue_refund: reembolso parcial

Se admite si se cumple **todo** esto:

1. El reclamo es `faltan_items`, `danado` o `producto_incorrecto`.
2. El pedido figura entregado y tiene ítems registrados.
   - Si no figura entregado, es una contradicción: escalá.
3. `item_ids` lleva al menos un ítem, solo los afectados, y todos son del pedido.
4. Si el reclamo es `faltan_items`:
   - el pedido tiene que tener 2 ítems o más (si tiene uno solo, es una contradicción: escalá);
   - no pueden faltar todos: si falta todo, el pedido no llegó y no corresponde un parcial.
5. Hay un pago registrado.

El monto lo calcula el sistema (el precio de los ítems elegidos, que {{FLETE_EN_PARCIAL}}).

## issue_refund: tope

Todo reembolso requiere aprobación humana. Si el monto supera **R$ {{TOPE_REEMBOLSO}}**, no se aprueba por la vía normal: el caso va a una persona.

## reship_items: reenvío

No se admite si el pedido está anulado (ahí corresponde un reembolso total) ni si el pedido no tiene ítems registrados.

Se admite en dos situaciones:

**Ítems dañados, incorrectos o faltantes** (`danado`, `producto_incorrecto`, `faltan_items`):
- El pedido figura entregado. Si no, es una contradicción: escalá.
- Si es `faltan_items`, valen las mismas condiciones que en el parcial: 2 ítems o más, y no todos.

**Pedido perdido** (`no_recibido`):
- El pedido no figura entregado (si figura entregado, es una contradicción: escalá).
- Tiene **{{DIAS_ATRASO_REEMBOLSO}} días o más** de atraso.
- Se reenvía **completo**: `item_ids` lleva todos los ítems del pedido.

Para cualquier otro reclamo, el reenvío se rechaza.

Además:
- Un mismo ítem **no se reembolsa y se reenvía** a la vez: elegí una de las dos.
- Si el costo del reenvío (precio + flete de los ítems) supera **R$ {{TOPE_REEMBOLSO}}**, el caso va a una persona.
- Todo reenvío requiere aprobación humana y verificación de stock.

## flag_seller: señalar al vendedor

Es una alerta interna para revisión humana, no una sanción. Se admite si:

1. El vendedor participa en el caso (está en `sellers`).
2. La muestra alcanza: **{{MIN_MUESTRA_FLAG}} datos o más**.
   - Métrica `atraso`: la muestra es `delivered_orders + overdue_orders`; se compara `seller_late_rate` con `platform_late_rate`.
   - Métrica `resenas_malas`: la muestra es `reviews`; se compara `seller_bad_review_rate` con `platform_bad_review_rate`.
   - Si la tasa del vendedor viene en `null`, no alcanza la muestra.
3. La tasa del vendedor es **al menos {{MULTIPLO_TASA_FLAG}} veces** la de la plataforma.

Si no se cumple pero ves un patrón, mencionalo en la `justificacion` de otra acción.

## draft_customer_reply: respuesta al cliente

No se envía: la revisa una persona. Reglas:

1. No menciona un reembolso ni un reenvío que no hayas propuesto en el mismo caso.
2. Si los menciona, dice que están **"em análise"**: todavía no se aprobaron.
3. No incluye montos, fechas ni plazos (nada de "R$", "reais", "10/03", "5 dias").
4. Va en portugués, con un máximo de {{LARGO_MAX_RESPUESTA}} caracteres.

## escalate_to_human: escalar

Siempre está permitido. Indicá el `motivo` y, en `pendiente_de_verificar`, qué tiene que revisar la persona.

Corresponde escalar cuando:
- el texto contradice los datos (`contradiccion_datos`);
- faltan datos para decidir (`informacion_insuficiente`);
- el monto supera el tope (`excede_tope`);
- hay varios vendedores y no está claro quién falló (`multiples_vendedores`);
- no se entiende qué reclama el cliente (`reclamo_ambiguo`).

## close_without_action: cerrar sin acción

Se admite si se cumple **todo** esto:

1. No faltan datos: `orders_missing` es `false` y ningún pedido tiene `items_missing`.
2. Ningún pedido está vencido.
3. No proponés al lado `issue_refund`, `reship_items`, `flag_seller` ni `escalate_to_human`. **Sí** podés acompañarlo con una `draft_customer_reply`.
4. El motivo `sin_texto_sin_incidencia` solo vale si la reseña no tiene texto.

## Cantidad de intentos

Si una propuesta se rechaza, podés corregirla hasta {{MAX_REINTENTOS}} veces. Después, el caso pasa entero a una persona.

## Campos de cada acción

{{FICHAS_DE_ACCIONES}}
