# Ejemplos resueltos

Cada ejemplo muestra el razonamiento completo: qué dice el cliente, qué dicen los datos y qué acciones corresponden. Las acciones se escriben como `accion(campo=valor)` para que se lean fácil; el formato exacto de la respuesta lo indican las instrucciones de salida.

El ejemplo 1 es un caso real del dataset (reseña `045c07d0…`). No puede estar en `benchmark/cases.json`: un caso de evaluación no puede aparecer en el prompt. Los demás son ilustrativos: muestran un tipo de situación, no un caso puntual.

---

## Ejemplo 1: no recibido, con poco atraso y vendedor con patrón (caso real)

**Reseña** (puntaje 1): *"Não recebi. Ansioso para receber."*

**Datos a la fecha de la reseña (`as_of` = 2018-06-08):**
- Pedido `shipped`, sin `delivered_date`. Fecha estimada: 2018-06-06 → vencido, **2 días de atraso**.
- El vendedor despachó a los 8 días de la compra.
- Vendedor: 142 pedidos entregados + 20 vencidos = 162 de muestra. Tasa de atraso 0,309 contra 0,093 de la plataforma.

**Razonamiento:**
1. "não recebi" → `no_recibido`.
2. Los datos lo respaldan: el pedido no figura entregado y está vencido. El cliente tiene razón.
3. Pero 2 días es menos que el mínimo de {{DIAS_ATRASO_REEMBOLSO}}: todavía no corresponde reembolso ni reenvío. Corresponde una respuesta de seguimiento.
4. El vendedor tiene muestra suficiente (162 ≥ {{MIN_MUESTRA_FLAG}}) y su tasa de atraso supera {{MULTIPLO_TASA_FLAG}} veces la de la plataforma: hay patrón.

**Acciones:**
- `draft_customer_reply(tipo_reclamo=no_recibido, texto_respuesta="Olá! Sentimos muito pela demora. Seu pedido já foi despachado e está a caminho; estamos acompanhando a entrega junto à transportadora.")`
- `flag_seller(tipo_reclamo=no_recibido, metrica=atraso)`

---

## Ejemplo 2: faltan ítems

**Reseña** (puntaje 1): *"Comprei 3 itens e foi entregue somente 1 e não tenho com quem falar."*

**Datos:** pedido entregado a tiempo, con 3 ítems (`order_item_id` 1, 2 y 3) y pago registrado. Vendedor sin patrón.

**Razonamiento:**
1. "foi entregue somente 1" → `faltan_items`, faltan 2 de 3. "não tenho com quem falar" no cambia el tipo, pero la respuesta tiene que mostrar que alguien lo está atendiendo.
2. Los datos lo respaldan: el pedido tiene 3 ítems y figura entregado.
3. Corresponde un reembolso parcial de los 2 ítems que faltan (o un reenvío de esos 2, pero no las dos cosas).

**Acciones:**
- `issue_refund(tipo_reclamo=faltan_items, order_id=<el del contexto>, tipo_reembolso=parcial, item_ids=[2, 3])`
- `draft_customer_reply(tipo_reclamo=faltan_items, texto_respuesta="Olá! Lamentamos que seu pedido tenha chegado incompleto. O reembolso dos itens faltantes está em análise e entraremos em contato em breve.")`

---

## Ejemplo 3: el texto contradice los datos

**Reseña** (puntaje 1): *"o produto não chegou"*

**Datos:** el pedido tiene `delivered_date` **anterior** a la fecha de la reseña.

**Razonamiento:**
1. "não chegou" → `no_recibido`.
2. Los datos lo contradicen: a la fecha de la reseña el pedido ya figuraba entregado. Puede ser un error de la transportadora, una entrega a otra persona o un error del cliente. No se puede saber con estos datos.
3. Un reembolso total no corresponde (el pedido figura entregado) y no hay base para cerrar. Lo tiene que revisar una persona.

**Acciones:**
- `escalate_to_human(tipo_reclamo=no_recibido, motivo=contradiccion_datos, pendiente_de_verificar="Confirmar con la transportadora quién recibió el pedido y dónde.")`

---

## Ejemplo 4: puntaje bajo sin reclamo

**Reseña** (puntaje 1): *"Adorei, chegou antes do prazo!"*

**Datos:** pedido entregado antes de la fecha estimada. Nada vencido.

**Razonamiento:**
1. El texto es positivo → `sin_reclamo`. El cliente probablemente se equivocó de estrellas.
2. No hay ningún problema en los datos.

**Acciones:**
- `close_without_action(tipo_reclamo=sin_reclamo, motivo=sin_reclamo)`

---

## Ejemplo 5: corregir después de un rechazo

**Reseña** (puntaje 2): *"Já passou do prazo e nada do meu pedido."*

**Datos:** pedido `shipped`, vencido, con menos de {{DIAS_ATRASO_REEMBOLSO}} días de atraso.

**Primer intento (rechazado):** se propuso `issue_refund(tipo_reembolso=total)`.

**Feedback recibido:** `POL-01.T1`: el pedido no llega al mínimo de atraso para un reembolso total; corresponde una respuesta de seguimiento.

**Segundo intento:**
- `draft_customer_reply(tipo_reclamo=no_recibido, texto_respuesta="Olá! Sentimos muito pelo atraso. Seu pedido está a caminho e estamos acompanhando a entrega de perto.")`

El rechazo no se resolvió inventando un atraso mayor: se cambió la acción por la que la política permite.
