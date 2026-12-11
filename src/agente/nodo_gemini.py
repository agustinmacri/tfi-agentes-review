import httpx2

from google.genai import errors

from src.agente.estado import EstadoAgente
from src.agente.gemini import generar_propuestas


def analizar_reclamo_con_gemini(
    estado: EstadoAgente,
) -> dict:
    """
    Nodo de LangGraph que utiliza Gemini
    para generar propuestas de resolución.
    """

    contexto = estado["contexto_caso"]

    if contexto is None:
        raise ValueError("No se puede analizar un reclamo sin contexto")

    try:
        propuestas = generar_propuestas(
            contexto,
            feedback=estado.get("rechazos_previos", []),
        )

    except (
        httpx2.TimeoutException,
        httpx2.NetworkError,
        errors.ServerError,
    ) as error:
        propuestas = [
            {
                "accion": "escalate_to_human",
                "datos": {
                    "tipo_reclamo": "otro",
                    "justificacion": (
                        "No fue posible completar el análisis "
                        "automático debido a una falla de Gemini."
                    ),
                    "motivo": "otro",
                    "pendiente_de_verificar": (
                        "Revisar manualmente el reclamo y "
                        "determinar la resolución correspondiente. "
                        f"Error técnico: {type(error).__name__}."
                    ),
                },
            }
        ]

    return {"propuestas": propuestas}
