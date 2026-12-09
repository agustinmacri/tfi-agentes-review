import os
import json

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError
from typing import Literal

from src.tools.acciones import ACCIONES
from src.agente.observabilidad import (
    observar_generacion,
    registrar_consumo,
)


# ==================================================
# 1. CONFIGURACIÓN
# ==================================================

load_dotenv()


# ==================================================
# 2. MODELOS DE RESPUESTA DE GEMINI
# ==================================================

# Gemini devuelve una estructura sencilla.
# Los datos específicos de cada acción se reciben
# como un texto JSON y se validan posteriormente.


class PropuestaGemini(BaseModel):
    accion: Literal[
        "issue_refund",
        "reship_items",
        "flag_seller",
        "draft_customer_reply",
        "escalate_to_human",
        "close_without_action",
    ]

    datos_json: str


class RespuestaGemini(BaseModel):
    propuestas: list[PropuestaGemini]


# ==================================================
# 3. INSTRUCCIONES DEL AGENTE
# ==================================================

INSTRUCCIONES = """
Sos un agente de resolución de reclamos de Olist.

Tu tarea es analizar el contexto de un reclamo
y proponer acciones apropiadas para resolverlo.

No ejecutás ninguna acción.
Solamente generás propuestas para su validación.


ACCIONES DISPONIBLES:

1. issue_refund
   Campos:
   - tipo_reclamo
   - justificacion
   - order_id
   - tipo_reembolso: total o parcial
   - item_ids: lista de enteros

2. reship_items
   Campos:
   - tipo_reclamo
   - justificacion
   - order_id
   - item_ids: lista de enteros no vacía

3. flag_seller
   Campos:
   - tipo_reclamo
   - justificacion
   - seller_id
   - metrica: atraso o resenas_malas

4. draft_customer_reply
   Campos:
   - tipo_reclamo
   - justificacion
   - texto_respuesta

5. escalate_to_human
   Campos:
   - tipo_reclamo
   - justificacion
   - motivo
   - pendiente_de_verificar: una frase que diga qué tiene que verificar la persona
     (mínimo 10 caracteres). Ejemplo: "Confirmar con la transportadora quién firmó la entrega."

6. close_without_action
   Campos:
   - tipo_reclamo
   - justificacion
   - motivo


CLASIFICACIÓN DEL RECLAMO:

El campo tipo_reclamo debe contener EXACTAMENTE
uno de los siguientes valores:

- no_recibido
- demora
- faltan_items
- danado
- producto_incorrecto
- calidad
- sin_reclamo
- otro

Nunca inventes categorías nuevas.
Nunca combines categorías.

Si el cliente menciona varios problemas,
seleccioná el problema principal.

Ejemplos:

"demora_y_producto_danado" es INVÁLIDO.
"danado" es VÁLIDO.
"demora" es VÁLIDO.


VALORES PERMITIDOS PARA ESCALAMIENTO:

El campo motivo de escalate_to_human debe ser:

- contradiccion_datos
- informacion_insuficiente
- excede_tope
- multiples_vendedores
- reclamo_ambiguo
- reintentos_agotados
- otro


VALORES PERMITIDOS PARA CIERRE:

El campo motivo de close_without_action debe ser:

- sin_reclamo
- reclamo_no_accionable
- ya_atendido
- sin_texto_sin_incidencia


REGLAS GENERALES:

- Utilizá exclusivamente las seis acciones.
- No inventes identificadores de pedidos.
- No inventes identificadores de productos.
- No inventes identificadores de vendedores.
- No inventes montos ni fechas.
- No propongas acciones sin evidencia suficiente.
- No prometas reembolsos ni reenvíos aprobados.
- Las respuestas al cliente deben estar en portugués.
- Las justificaciones deben tener al menos 20 caracteres.
- Completá todos los campos obligatorios.

Si orders_missing es true:
- Solo podés proponer draft_customer_reply
  o escalate_to_human.

Si falta información:
- Podés solicitarla mediante draft_customer_reply.
- También podés proponer escalate_to_human
  cuando se requiera intervención humana.

Si recibís feedback de validación:
- Revisá los errores.
- Corregí la propuesta.
- No inventes datos para satisfacer la validación.


REGLAS DE LAS POLÍTICAS:


issue_refund (total):
- Solo si el pedido está cancelado o no disponible, o si el cliente no lo recibió
  o reclama demora con 7 días o más de atraso a la fecha de la reseña.
- Nunca si el pedido figura entregado.
- item_ids tiene que ir vacío.

issue_refund (parcial):
- Solo si el pedido figura entregado y el reclamo es faltan_items, danado
  o producto_incorrecto.
- item_ids lleva solo los ítems afectados. Si faltan todos, el pedido no llegó:
  no corresponde un parcial.

issue_refund (total y parcial):
- El monto lo calcula el sistema: no lo menciones.
- Si supera R$ 1000, lo decide una persona.

reship_items:
- Solo para ítems entregados con daños, equivocados o faltantes.
- Nunca reenvíes y reembolses los mismos ítems.
- Si el pedido fue cancelado, corresponde un reembolso total, no un reenvío.

flag_seller:
- Solo si la tasa del vendedor es al menos el doble que la de la plataforma
  y tiene al menos 20 casos de muestra.
- Compará en sellers del contexto: seller_late_rate con platform_late_rate
  (metrica atraso) o seller_bad_review_rate con platform_bad_review_rate
  (metrica resenas_malas).

draft_customer_reply:
- Si menciona un reembolso o un reenvío, esa acción tiene que estar propuesta
  y la respuesta tiene que decir que está "em análise".
- No incluyas montos, fechas ni plazos.

close_without_action:
- No la uses si hay un pedido vencido (pasó la fecha estimada y no se entregó).
- Nunca junto con otra acción.

Contradicciones:
- Si el pedido figura entregado y el cliente dice que no lo recibió,
  proponé escalate_to_human.

FORMATO DE RESPUESTA:

Devolvé un objeto con una lista llamada "propuestas".

Cada propuesta debe contener:

- accion: nombre de la acción.
- datos_json: texto con un objeto JSON válido.

Ejemplo:

{
  "propuestas": [
    {
      "accion": "draft_customer_reply",
      "datos_json": "{\\"tipo_reclamo\\": \\"danado\\", \\"justificacion\\": \\"El cliente informa daños en el embalaje y es necesario verificar el estado del producto.\\", \\"texto_respuesta\\": \\"Olá! Sentimos muito pelo ocorrido. Poderia confirmar se o produto sofreu algum dano?\\"}"
    }
  ]
}

El campo datos_json debe ser un string que contenga
un objeto JSON, no un objeto JSON directamente.
"""


# ==================================================
# 4. VALIDACIÓN DE PROPUESTAS
# ==================================================


def validar_propuestas_llm(
    resultado: RespuestaGemini,
) -> list[dict]:
    """
    Valida las propuestas generadas por Gemini
    utilizando las clases Pydantic del proyecto.

    No evalúa las políticas comerciales.
    """

    propuestas_validadas = []

    for propuesta in resultado.propuestas:
        nombre_accion = propuesta.accion

        # Convertir el texto JSON a un diccionario.
        datos = json.loads(propuesta.datos_json)

        if not isinstance(datos, dict):
            raise ValueError("Los datos de la acción deben ser un objeto JSON.")

        # Obtener el modelo Pydantic correspondiente.
        modelo_accion = ACCIONES[nombre_accion]

        # Validar campos y valores permitidos.
        datos_validados = modelo_accion.model_validate(datos)

        propuestas_validadas.append(
            {
                "accion": nombre_accion,
                "datos": datos_validados.model_dump(),
            }
        )

    return propuestas_validadas


# ==================================================
# 5. FUNCIÓN PRINCIPAL
# ==================================================


def generar_propuestas(
    contexto: dict,
    feedback: list[dict] | None = None,
) -> list[dict]:
    """
    Recibe el contexto de un reclamo y genera
    propuestas de resolución utilizando Gemini.

    Registra las llamadas al modelo mediante Langfuse
    cuando la observabilidad está configurada.

    Parámetros:
        contexto:
            Datos del reclamo recuperados
            por el Context Builder.

        feedback:
            Errores o comentarios de validaciones
            anteriores, si existen.

    Devuelve:
        Lista de propuestas compatibles
        con validar_caso().
    """

    client = genai.Client(
        api_key=os.environ["GEMINI_API_KEY"],
        http_options=types.HttpOptions(
            timeout=30000,
            retry_options=types.HttpRetryOptions(
                attempts=1,
            ),
        ),
    )

    # Incorporar contexto y feedback.
    contenido = {
        "contexto": contexto,
        "feedback_politicas": feedback or [],
    }

    # Máximo de intentos ante errores de formato.
    max_intentos = 2

    # Modelo utilizado para la generación.
    modelo = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

    for intento in range(max_intentos):
        # Observabilidad: registrar cada llamada a Gemini.
        # No se envía el contexto ni el texto del reclamo.
        with observar_generacion(
            modelo,
            intento + 1,
        ) as generacion:
            respuesta = client.models.generate_content(
                model=modelo,
                contents=json.dumps(
                    contenido,
                    ensure_ascii=False,
                    default=str,
                ),
                config=types.GenerateContentConfig(
                    system_instruction=INSTRUCCIONES,
                    response_mime_type="application/json",
                    response_schema=RespuestaGemini,
                ),
            )

            # Registrar el consumo de tokens informado
            # por Gemini en la generación de Langfuse.
            registrar_consumo(generacion, respuesta)

        if not respuesta.text:
            raise ValueError("Gemini no devolvió contenido.")

        try:
            # Validar la estructura general.
            resultado = RespuestaGemini.model_validate_json(respuesta.text)

            # Validar cada acción con Pydantic.
            propuestas = validar_propuestas_llm(resultado)

            return propuestas

        except (
            ValidationError,
            json.JSONDecodeError,
            ValueError,
        ) as error:
            # Si ya agotamos los intentos,
            # informar el problema.
            if intento == max_intentos - 1:
                raise ValueError(
                    "Gemini no generó propuestas "
                    "válidas después de "
                    f"{max_intentos} intentos. "
                    f"Último error: {error}"
                ) from error

            # Devolver el error a Gemini
            # para que corrija su respuesta.
            contenido["error_validacion"] = str(error)
            contenido["respuesta_anterior"] = respuesta.text

    raise RuntimeError("No se pudieron generar propuestas.")
