from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import interrupt
from psycopg.rows import dict_row


def crear_serializador():
    """Serializador de checkpoints que permite recuperar los Resultado guardados."""
    return JsonPlusSerializer(
        allowed_msgpack_modules=[("src.politicas.resultado", "Resultado")],
    )


@contextmanager
def abrir_checkpointer_postgres(dsn):
    """PostgresSaver con la conexión que exige LangGraph y el serializador de Resultado.

    from_conn_string() no acepta serde. Llamar .setup() una vez para crear las tablas.
    """
    with psycopg.connect(dsn, autocommit=True, prepare_threshold=0, row_factory=dict_row) as conexion:
        yield PostgresSaver(conexion, serde=crear_serializador())


# Rutas que necesitan una persona; las posiciones de la hoja cuentan solo estas tareas.
RUTAS_HUMANAS = ("aprobar", "escalar")


def obtener_tareas_humanas(tareas):
    """Devuelve las tareas de despacho que requieren intervención humana."""
    return [
        tarea
        for tarea in tareas
        if tarea["ruta"] in RUTAS_HUMANAS
    ]


def _armar_hoja_de_revision(posicion, tarea):
    """Lo que ve la persona de cada tarea."""
    hoja = {"posicion": posicion, "ruta": tarea["ruta"]}

    # Escalamiento del caso completo: el historial de rechazos y el último intento.
    if "rechazos_previos" in tarea:
        hoja["motivo_escalamiento"] = tarea.get("motivo")
        hoja["rechazos_previos"] = tarea["rechazos_previos"]
        hoja["propuestas"] = tarea.get("propuestas", [])
        return hoja

    # Tarea por propuesta: la propuesta y lo que dijo la política.
    hoja["propuesta"] = tarea.get("propuesta")
    resultado = tarea.get("resultado")
    if resultado is not None:
        hoja["politica_id"] = resultado.politica_id
        hoja["motivo"] = resultado.motivo
        if resultado.monto_calculado is not None:
            hoja["monto_calculado"] = resultado.monto_calculado
    return hoja


ESTADO_POR_DECISION = {
    "aprobar": "aprobada",
    "rechazar": "rechazada",
    "confirmar_escalamiento": "escalada",
}


def _aplicar_decisiones(tareas, decisiones):
    """Copia las tareas con el estado que eligió la persona; posicion cuenta solo las tareas humanas."""
    indices_humanos = [
        indice for indice, tarea in enumerate(tareas)
        if tarea["ruta"] in RUTAS_HUMANAS
    ]
    nuevas = [dict(tarea) for tarea in tareas]
    for item in decisiones:
        nuevas[indices_humanos[item["posicion"]]]["estado"] = ESTADO_POR_DECISION[item["decision"]]
    return nuevas


def revisar_tareas_humanas(estado):
    """Pausa el flujo cuando hay tareas que requieren revisión humana.

    Al reanudar, LangGraph vuelve a ejecutar este nodo desde el principio: no escribir en la
    base acá (se duplicaría por cada reanudación). Eso va en un nodo posterior.
    """
    tareas = estado.get("tareas_despacho", [])
    tareas_humanas = obtener_tareas_humanas(tareas)
    if not tareas_humanas:
        return {}

    datos_revision = {
        "tareas_humanas": [
            _armar_hoja_de_revision(posicion, tarea)
            for posicion, tarea in enumerate(tareas_humanas)
        ],
    }

    while True:
        respuesta = interrupt(datos_revision)
        try:
            cambios = validar_respuesta_humana(respuesta, tareas_humanas)
        except ValueError as error:
            datos_revision = {**datos_revision, "error": str(error)}
            continue
        cambios["tareas_despacho"] = _aplicar_decisiones(tareas, cambios["decisiones_humanas"])
        return cambios


def validar_respuesta_humana(respuesta, tareas_humanas):
    """Exige {"decisiones": [{"posicion", "decision"}, ...]}, una por tarea."""
    if not isinstance(respuesta, dict):
        raise ValueError("La respuesta humana debe ser un diccionario.")

    decisiones = respuesta.get("decisiones")
    if not isinstance(decisiones, list) or len(decisiones) != len(tareas_humanas):
        raise ValueError("Se requiere una decisión por cada tarea humana.")

    permitidas_por_ruta = {
        "aprobar": ("aprobar", "rechazar"),
        "escalar": ("confirmar_escalamiento",),
    }
    posiciones_vistas = set()
    decisiones_validadas = []

    for item in decisiones:
        if not isinstance(item, dict):
            raise ValueError("Cada decisión debe ser un diccionario.")

        posicion = item.get("posicion")
        if (
            type(posicion) is not int
            or not 0 <= posicion < len(tareas_humanas)
            or posicion in posiciones_vistas
        ):
            raise ValueError("La posición de la tarea es inválida o está repetida.")

        ruta = tareas_humanas[posicion]["ruta"]
        decision = item.get("decision")
        if decision not in permitidas_por_ruta[ruta]:
            raise ValueError("La decisión no corresponde a la ruta de la tarea.")

        posiciones_vistas.add(posicion)
        decisiones_validadas.append({"posicion": posicion, "decision": decision})

    return {"decisiones_humanas": decisiones_validadas}
