import os
import logging
from contextlib import contextmanager
from functools import wraps

from langfuse import get_client
from langgraph.errors import GraphInterrupt


logger = logging.getLogger(__name__)


def observabilidad_activa() -> bool:
    return (
        os.getenv("LANGFUSE_ENABLED", "false").lower() == "true"
        and bool(os.getenv("LANGFUSE_PUBLIC_KEY"))
        and bool(os.getenv("LANGFUSE_SECRET_KEY"))
    )


def registrar_error_telemetria(error):
    logger.warning(
        "Falla de observabilidad: %s",
        type(error).__name__,
    )


# ==================================================
# 1. OBSERVACIÓN SEGURA
# ==================================================


@contextmanager
def observacion_segura(**kwargs):

    if not observabilidad_activa():
        yield None
        return

    try:
        langfuse = get_client()
        gestor = langfuse.start_as_current_observation(**kwargs)
        observacion = gestor.__enter__()

    except Exception as error:
        registrar_error_telemetria(error)
        yield None
        return

    try:
        yield observacion

    except GraphInterrupt:
        # La pausa de revisión humana no es un error; no se envía su contenido.
        try:
            observacion.update(metadata={"pausa_revision_humana": True})
            gestor.__exit__(None, None, None)
        except Exception as error_telemetria:
            registrar_error_telemetria(error_telemetria)

        raise

    except BaseException as error:
        # Conservar los errores originales del agente.
        try:
            gestor.__exit__(
                type(error),
                error,
                error.__traceback__,
            )
        except Exception as error_telemetria:
            registrar_error_telemetria(error_telemetria)

        raise

    else:
        try:
            gestor.__exit__(None, None, None)

        except Exception as error:
            registrar_error_telemetria(error)


# ==================================================
# 2. GENERACIONES DE GEMINI
# ==================================================


@contextmanager
def observar_generacion(modelo: str, intento: int):

    with observacion_segura(
        name="gemini.generar_propuestas",
        as_type="generation",
        model=modelo,
        metadata={"intento": intento},
    ) as generacion:
        yield generacion


def registrar_consumo(generacion, respuesta):

    if generacion is None:
        return

    try:
        uso = respuesta.usage_metadata

        if uso is not None:
            tokens = {
                "input": uso.prompt_token_count,
                "output": uso.candidates_token_count,
                "total": uso.total_token_count,
            }

            generacion.update(
                usage_details={
                    clave: valor for clave, valor in tokens.items() if valor is not None
                }
            )

    except Exception as error:
        registrar_error_telemetria(error)


# ==================================================
# 3. INSTRUMENTACIÓN DE LANGGRAPH
# ==================================================


def instrumentar_nodo(nombre, funcion):

    @wraps(funcion)
    def nodo_instrumentado(estado):

        with observacion_segura(
            name=nombre,
            as_type="span",
        ):
            return funcion(estado)

    return nodo_instrumentado


# ==================================================
# 4. TRAZA PRINCIPAL
# ==================================================


@contextmanager
def observar_ejecucion():

    with observacion_segura(
        name="olist.procesar_reclamo",
        as_type="span",
    ) as traza:
        yield traza


def registrar_resultado(traza, resumen):

    if traza is None:
        return

    try:
        traza.update(output=resumen)

    except Exception as error:
        registrar_error_telemetria(error)


# ==================================================
# 5. EXPORTACIÓN DE TELEMETRÍA
# ==================================================


def enviar_trazas():

    if not observabilidad_activa():
        return

    try:
        get_client().flush()

    except Exception as error:
        registrar_error_telemetria(error)
