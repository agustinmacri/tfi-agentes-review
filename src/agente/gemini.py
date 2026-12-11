import hashlib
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
from src.skills.cargador import cargar_skill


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

# El conocimiento del dominio (procedimiento, políticas, expresiones en portugués,
# ejemplos y campos de cada acción) está en la skill src/skills/verificar-reclamo/.
# Acá queda solo lo que depende de cómo le pedimos la respuesta a Gemini.

SKILL = "verificar-reclamo"

FORMATO_RESPUESTA = """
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


def modelo_gemini() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


def version_prompt() -> str:
    """Huella corta del texto que recibe Gemini: cambia si cambia la skill o el formato."""
    return hashlib.sha256(instrucciones_del_agente().encode("utf-8")).hexdigest()[:8]


def instrucciones_del_agente() -> str:
    """La skill completa más el formato de salida propio de Gemini."""
    return cargar_skill(SKILL) + "\n\n---\n\n" + FORMATO_RESPUESTA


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
                attempts=3,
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
    modelo = modelo_gemini()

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
                    system_instruction=instrucciones_del_agente(),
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
