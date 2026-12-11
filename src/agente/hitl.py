from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import interrupt
from psycopg.rows import dict_row

from src.politicas.validador import validar_caso
from src.tools.acciones import ACCIONES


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


# --- Qué puede decidir la persona ---

# Campos que la persona puede cambiar al modificar. Ajusta CÓMO se resuelve el caso, no
# SOBRE QUÉ: el pedido (order_id) y el vendedor (seller_id) no se cambian; para eso se rechaza.
# Las acciones que no están acá (responder, escalar, cerrar) no se modifican.
CAMPOS_MODIFICABLES = {
    "issue_refund": ("tipo_reembolso", "item_ids"),
    "reship_items": ("item_ids",),
    "flag_seller": ("metrica",),
}

LARGO_MIN_COMENTARIO = 10


def campos_modificables(tarea):
    """Los campos que se pueden cambiar en esta tarea; vacío si no se puede modificar.

    Se puede modificar una tarea por propuesta con una acción concreta, tanto si va a
    aprobación como si la política la escaló (por ejemplo, un reembolso que supera el tope).
    El escalamiento del caso completo y escalate_to_human no tienen una acción que modificar.
    """
    propuesta = tarea.get("propuesta")
    if propuesta is None:
        return ()
    return CAMPOS_MODIFICABLES.get(propuesta["accion"], ())


def decisiones_posibles(tarea):
    """Las decisiones que acepta la tarea según su ruta."""
    base = {"aprobar": ["aprobar", "rechazar"], "escalar": ["confirmar_escalamiento"]}[tarea["ruta"]]
    if campos_modificables(tarea):
        return base + ["modificar"]
    return base


def _armar_hoja_de_revision(posicion, tarea):
    """Lo que ve la persona de cada tarea."""
    hoja = {"posicion": posicion, "ruta": tarea["ruta"], "decisiones_posibles": decisiones_posibles(tarea)}

    # Escalamiento del caso completo: el historial de rechazos y el último intento.
    if "rechazos_previos" in tarea:
        hoja["motivo_escalamiento"] = tarea.get("motivo")
        hoja["rechazos_previos"] = tarea["rechazos_previos"]
        hoja["propuestas"] = tarea.get("propuestas", [])
        return hoja

    # Tarea por propuesta: la propuesta y lo que dijo la política.
    hoja["propuesta"] = tarea.get("propuesta")
    if campos_modificables(tarea):
        hoja["campos_modificables"] = list(campos_modificables(tarea))
    resultado = tarea.get("resultado")
    if resultado is not None:
        hoja["politica_id"] = resultado.politica_id
        hoja["motivo"] = resultado.motivo
        if resultado.monto_calculado is not None:
            hoja["monto_calculado"] = resultado.monto_calculado
    return hoja


# "modificada" = aprobada con los cambios de la persona, ya revalidados por la política.
ESTADO_POR_DECISION = {
    "aprobar": "aprobada",
    "rechazar": "rechazada",
    "modificar": "modificada",
    "confirmar_escalamiento": "escalada",
}


def _indices_humanos(tareas):
    """Para cada posición de la hoja, el índice de su tarea en tareas_despacho."""
    return [indice for indice, tarea in enumerate(tareas) if tarea["ruta"] in RUTAS_HUMANAS]


def _revalidar_modificaciones(estado, tareas, decisiones):
    """Aplica los cambios de la persona y vuelve a pasar el caso por la política.

    Devuelve {índice de la tarea: (propuesta nueva, resultado nuevo)}. Una persona no puede
    saltarse la política: si el cambio no queda aprobable, o hace que otra propuesta del caso
    deje de cumplirla (por ejemplo, reembolsar y reenviar el mismo ítem), es un error.
    """
    modificaciones = [item for item in decisiones if item["decision"] == "modificar"]
    if not modificaciones:
        return {}

    indices_humanos = _indices_humanos(tareas)
    propuestas = [dict(propuesta) for propuesta in estado["propuestas"]]
    resultados_antes = estado["resultados_validacion"]

    # índice de la propuesta → (índice de la tarea, posición en la hoja)
    modificadas = {}
    for item in modificaciones:
        indice_tarea = indices_humanos[item["posicion"]]
        indice = tareas[indice_tarea]["indice"]
        original = propuestas[indice]
        propuestas[indice] = {"accion": original["accion"], "datos": {**original["datos"], **item["cambios"]}}
        modificadas[indice] = (indice_tarea, item["posicion"])

    # Lo que la persona rechaza en esta misma respuesta no se va a ejecutar: no cuenta para la política.
    rechazadas = {
        tareas[indices_humanos[item["posicion"]]]["indice"]
        for item in decisiones
        if item["decision"] == "rechazar"
    }
    vigentes = [indice for indice in range(len(propuestas)) if indice not in rechazadas]
    resultados = list(resultados_antes)
    nuevos = validar_caso([propuestas[indice] for indice in vigentes], estado["contexto_caso"])
    for indice, resultado in zip(vigentes, nuevos):
        resultados[indice] = resultado

    for indice, (_, posicion) in modificadas.items():
        resultado = resultados[indice]
        if resultado.ruta != "aprobar":
            raise ValueError(
                f"La modificación de la tarea {posicion} no cumple la política "
                f"({resultado.politica_id}): {resultado.motivo}"
            )

    for indice, (antes, despues) in enumerate(zip(resultados_antes, resultados)):
        if indice not in modificadas and despues.ruta == "rechazar" and antes.ruta != "rechazar":
            raise ValueError(
                f"La modificación hace que otra propuesta del caso ({propuestas[indice]['accion']}) "
                f"deje de cumplir la política ({despues.politica_id}): {despues.motivo}"
            )

    return {
        indice_tarea: (_con_tipos_validados(propuestas[indice]), resultados[indice])
        for indice, (indice_tarea, _) in modificadas.items()
    }


def _con_tipos_validados(propuesta):
    """La propuesta con los valores como los dejó Pydantic (por ejemplo, "3" → 3)."""
    ficha = ACCIONES[propuesta["accion"]].model_validate(propuesta["datos"])
    return {"accion": propuesta["accion"], "datos": ficha.model_dump(exclude_unset=True)}


def _aplicar_decisiones(tareas, decisiones, modificaciones=None):
    """Copia las tareas con el estado que eligió la persona; posicion cuenta solo las tareas humanas.

    Una tarea modificada guarda la propuesta y el resultado nuevos, los originales y el comentario.
    """
    modificaciones = modificaciones or {}
    indices_humanos = _indices_humanos(tareas)
    nuevas = [dict(tarea) for tarea in tareas]
    for item in decisiones:
        indice_tarea = indices_humanos[item["posicion"]]
        tarea = nuevas[indice_tarea]
        tarea["estado"] = ESTADO_POR_DECISION[item["decision"]]
        if item["decision"] == "modificar":
            propuesta, resultado = modificaciones[indice_tarea]
            tarea["propuesta_original"] = tarea["propuesta"]
            tarea["resultado_original"] = tarea["resultado"]
            tarea["propuesta"] = propuesta
            tarea["resultado"] = resultado
            tarea["comentario_humano"] = item["comentario"]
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
            modificaciones = _revalidar_modificaciones(estado, tareas, cambios["decisiones_humanas"])
        except ValueError as error:
            datos_revision = {**datos_revision, "error": str(error)}
            continue
        cambios["tareas_despacho"] = _aplicar_decisiones(tareas, cambios["decisiones_humanas"], modificaciones)
        return cambios


def _validar_modificacion(item, tarea):
    """Controla la forma de una decisión "modificar"; la política se revisa después."""
    cambios = item.get("cambios")
    if not isinstance(cambios, dict) or not cambios:
        raise ValueError("Para modificar hay que indicar los cambios: {\"campo\": valor_nuevo}.")

    permitidos = campos_modificables(tarea)
    no_permitidos = sorted(set(cambios) - set(permitidos))
    if no_permitidos:
        raise ValueError(
            f"No se pueden modificar {', '.join(no_permitidos)} en {tarea['propuesta']['accion']}. "
            f"Se pueden modificar: {', '.join(permitidos)}."
        )

    comentario = item.get("comentario")
    if not isinstance(comentario, str) or len(comentario.strip()) < LARGO_MIN_COMENTARIO:
        raise ValueError(
            f"Para modificar hay que explicar el motivo en un comentario de al menos "
            f"{LARGO_MIN_COMENTARIO} caracteres."
        )
    return {"cambios": cambios, "comentario": comentario.strip()}


def validar_respuesta_humana(respuesta, tareas_humanas):
    """Exige {"decisiones": [{"posicion", "decision"}, ...]}, una por tarea.

    "modificar" lleva además "cambios" ({campo: valor nuevo}) y "comentario".
    """
    if not isinstance(respuesta, dict):
        raise ValueError("La respuesta humana debe ser un diccionario.")

    decisiones = respuesta.get("decisiones")
    if not isinstance(decisiones, list) or len(decisiones) != len(tareas_humanas):
        raise ValueError("Se requiere una decisión por cada tarea humana.")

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

        tarea = tareas_humanas[posicion]
        decision = item.get("decision")
        if decision not in decisiones_posibles(tarea):
            raise ValueError("La decisión no corresponde a la ruta de la tarea.")

        posiciones_vistas.add(posicion)
        validada = {"posicion": posicion, "decision": decision}
        if decision == "modificar":
            validada.update(_validar_modificacion(item, tarea))
        decisiones_validadas.append(validada)

    return {"decisiones_humanas": decisiones_validadas}
