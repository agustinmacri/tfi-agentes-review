
from src.politicas.validador import validar_caso

from src.agente.estado import EstadoAgente
from src.context import get_case_context
from src.politicas.parametros import MAX_REINTENTOS

def cargar_contexto(estado: EstadoAgente) -> dict:
    id_resena = estado["id_resena"]

    contexto = get_case_context(id_resena)

    return {"contexto_caso": contexto}


def analizar_reclamo(estado: EstadoAgente) -> dict:
    contexto = estado["contexto_caso"]

    # Verificamos que la reseña exista.
    if contexto is None:
        raise ValueError("No se encontró la reseña en PostgreSQL")

    # Sin LLM todavía: no propone nada (el nodo de Gemini lo reemplaza).
    return {"propuestas": []}


def decidir_segun_contexto(estado: EstadoAgente) -> str:
    # Si la reseña no existe, no podemos analizarla.
    if estado["contexto_caso"] is None:
        return "resena_inexistente"

    # Si existe, continuamos con el análisis.
    return "contexto_disponible"



def validar_politicas(estado: EstadoAgente) -> dict:
    # Recuperamos las propuestas y el contexto del caso.
    propuestas = estado.get("propuestas", [])
    contexto = estado["contexto_caso"]

    # No podemos validar políticas sin contexto.
    if contexto is None:
        raise ValueError("No se puede validar un caso sin contexto")

    # Aplicamos el motor de políticas de Agustín.
    resultados = validar_caso(propuestas, contexto)

    intentos = estado.get("intentos", 0) + 1
    notas = []

    if not propuestas:
        notas.append({
            "intento": intentos,
            "accion": "ninguna",
            "politica_id": "SIN_PROPUESTAS",
            "motivo": "No propusiste ninguna acción. Proponé al menos una; si no corresponde ninguna, usá escalate_to_human o close_without_action.",
        })

    for propuesta, resultado in zip(propuestas, resultados):
        if resultado.ruta == "rechazar":
            notas.append({
                "intento": intentos,
                "accion": propuesta["accion"],
                "politica_id": resultado.politica_id,
                "motivo": resultado.motivo,
            })

    # LangGraph incorpora los resultados al estado.
    return {"resultados_validacion": resultados, "intentos": intentos, "rechazos_previos": notas}


def asociar_propuestas_resultados(estado: EstadoAgente) -> list[dict]:
    # Recuperamos las propuestas y sus resultados.
    propuestas = estado.get("propuestas", [])
    resultados = estado.get("resultados_validacion", [])

    # Debe existir un resultado por cada propuesta.
    if len(propuestas) != len(resultados):
        raise ValueError(
            "La cantidad de propuestas no coincide "
            "con la cantidad de resultados"
        )

    # Conservamos la correspondencia entre cada propuesta
    # y la decisión del motor de políticas.
    asociaciones = []

    for indice, (propuesta, resultado) in enumerate(
        zip(propuestas, resultados)
    ):
        asociaciones.append({
            "indice": indice,
            "propuesta": propuesta,
            "resultado": resultado
        })

    return asociaciones


def preparar_despacho(estado: EstadoAgente) -> dict:
    """
    Prepara las tareas según los resultados de las políticas.
    No ejecuta acciones comerciales.
    """

    # Asociamos cada propuesta con su resultado.
    asociaciones = asociar_propuestas_resultados(estado)

    tareas = []

    for asociacion in asociaciones:
        resultado = asociacion["resultado"]

        if resultado.ruta == "rechazar":
            raise ValueError(
                f"preparar_despacho recibió una propuesta con ruta rechazar: {asociacion['propuesta']['accion']}"
            )

        tarea = {
            "indice": asociacion["indice"],
            "propuesta": asociacion["propuesta"],
            "resultado": resultado,
            "ruta": resultado.ruta,
            "estado": "pendiente"
        }

        tareas.append(tarea)

    return {"tareas_despacho": tareas, "stop_reason": "final"}

def decidir_tras_validacion(estado: EstadoAgente) -> str:
    """
    Decide el siguiente paso tras la validación de políticas.
    """
    resultados = estado.get("resultados_validacion", [])
    intentos = estado.get("intentos", 0)

    hay_que_corregir = not resultados or any(resultado.ruta == "rechazar" for resultado in resultados)

    if not hay_que_corregir:
        return "despachar"
    if intentos <= MAX_REINTENTOS:
        return "reintentar"
    return "agotado"


def escalar_caso(estado: EstadoAgente) -> dict:
    """Escala el caso completo a una persona cuando se agotan los reintentos."""
    resultados = estado.get("resultados_validacion", [])
    rechazos = estado.get("rechazos_previos", [])

    if all(nota["politica_id"] == "SIN_PROPUESTAS" for nota in rechazos):
        stop_reason = "sin_propuestas"
    else:
        stop_reason = "max_reintentos"

    tarea = {
        "ruta": "escalar",
        "estado": "pendiente",
        "motivo": "reintentos_agotados",
        "rechazos_previos": rechazos,
        "propuestas": estado.get("propuestas", []),
        "resultados": resultados,
    }

    return {"tareas_despacho": [tarea], "stop_reason": stop_reason}