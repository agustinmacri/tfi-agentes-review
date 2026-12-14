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


# Rutas que necesitan una persona; las posiciones de la hoja cuentan solo las tareas humanas.
RUTAS_HUMANAS = ("aprobar", "escalar")


def _es_respuesta(tarea):
    return (tarea.get("propuesta") or {}).get("accion") == "draft_customer_reply"


def _indices_humanos(tareas):
    """Para cada posición de la hoja, el índice de su tarea en tareas_despacho.

    Si el caso ya pasa por una persona, la respuesta al cliente también: puede mencionar lo que
    esa persona rechace o cambie.
    """
    humanos = [indice for indice, tarea in enumerate(tareas) if tarea["ruta"] in RUTAS_HUMANAS]
    if not humanos:
        return []
    respuestas = [indice for indice, tarea in enumerate(tareas) if tarea["ruta"] == "registrar" and _es_respuesta(tarea)]
    return sorted(humanos + respuestas)


def obtener_tareas_humanas(tareas):
    """Devuelve las tareas de despacho que requieren intervención humana."""
    return [tareas[indice] for indice in _indices_humanos(tareas)]


def decidir_si_hay_revision(estado):
    """Después de la política: a una persona si hay algo para aprobar o escalar; si no, el caso
    termina solo (por ejemplo, un caso con solo una respuesta al cliente)."""
    if obtener_tareas_humanas(estado.get("tareas_despacho", [])):
        return "hay_para_revisar"
    return "automatico"


# --- Qué puede decidir la persona ---

# Campos que la persona puede cambiar al modificar. Ajusta CÓMO se resuelve el caso, no
# SOBRE QUÉ: el pedido (order_id) y el vendedor (seller_id) no se cambian; para eso se rechaza.
# Las acciones que no están acá (escalar, cerrar) no se modifican.
CAMPOS_MODIFICABLES = {
    "issue_refund": ("tipo_reembolso", "item_ids"),
    "reship_items": ("item_ids",),
    "flag_seller": ("metrica",),
    "draft_customer_reply": ("texto_respuesta",),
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
    """Las decisiones que acepta la tarea según su ruta.

    Quien revisa es el último nivel: un escalamiento no se confirma, se rechaza (marcando si lo
    resuelve por fuera del sistema) o se modifica si la acción lo permite.
    """
    base = {
        "aprobar": ["aprobar", "rechazar"],
        "registrar": ["aprobar", "rechazar"],
        "escalar": ["rechazar"],
    }[tarea["ruta"]]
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
}


def _revalidar_caso(estado, tareas, decisiones):
    """Aplica los cambios y rechazos de la persona y vuelve a pasar el caso por la política.

    Devuelve {índice de la tarea: (propuesta nueva, resultado nuevo)} de las modificadas. Una
    persona no puede saltarse la política: si un cambio no la cumple, o si las decisiones hacen
    que otra propuesta deje de cumplirla (reenviar un ítem que se reembolsa, o una respuesta que
    menciona un reembolso rechazado), es un error.
    """
    indices_humanos = _indices_humanos(tareas)
    # Solo cuentan las tareas por propuesta; el escalamiento del caso completo no tiene "indice".
    cambian = [
        item for item in decisiones
        if item["decision"] in ("modificar", "rechazar") and "indice" in tareas[indices_humanos[item["posicion"]]]
    ]
    if not cambian:
        return {}

    modificaciones = [item for item in cambian if item["decision"] == "modificar"]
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
        for item in cambian
        if item["decision"] == "rechazar"
    }
    vigentes = [indice for indice in range(len(propuestas)) if indice not in rechazadas]
    resultados = list(resultados_antes)
    nuevos = validar_caso([propuestas[indice] for indice in vigentes], estado["contexto_caso"])
    for indice, resultado in zip(vigentes, nuevos):
        resultados[indice] = resultado

    for indice, (_, posicion) in modificadas.items():
        resultado = resultados[indice]
        if resultado.ruta not in ("aprobar", "registrar"):
            raise ValueError(
                f"La modificación de la tarea {posicion} no cumple la política "
                f"({resultado.politica_id}): {resultado.motivo}"
            )

    posicion_de = {tareas[i]["indice"]: posicion for posicion, i in enumerate(indices_humanos) if "indice" in tareas[i]}
    for indice, (antes, despues) in enumerate(zip(resultados_antes, resultados)):
        if indice not in modificadas and despues.ruta == "rechazar" and antes.ruta != "rechazar":
            donde = f", tarea {posicion_de[indice]} de la hoja" if indice in posicion_de else ""
            raise ValueError(
                f"Con estas decisiones, otra propuesta del caso ({propuestas[indice]['accion']}{donde}) "
                f"deja de cumplir la política ({despues.politica_id}): {despues.motivo} "
                "Modificala o rechazala."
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
        if "comentario" in item:
            tarea["comentario_humano"] = item["comentario"]
        if item.get("resuelto_por_fuera"):
            tarea["resuelto_por_fuera"] = True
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
            modificaciones = _revalidar_caso(estado, tareas, cambios["decisiones_humanas"])
        except ValueError as error:
            datos_revision = {**datos_revision, "error": str(error)}
            continue
        cambios["tareas_despacho"] = _aplicar_decisiones(tareas, cambios["decisiones_humanas"], modificaciones)
        if isinstance(respuesta.get("revisor"), str) and respuesta["revisor"].strip():
            cambios["revisor"] = respuesta["revisor"].strip()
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

    return {"cambios": cambios, "comentario": _validar_comentario(item, "modificar")}


def _validar_rechazo(item):
    """El comentario es opcional, salvo que la persona lo resuelva por fuera del sistema."""
    por_fuera = item.get("resuelto_por_fuera", False)
    if not isinstance(por_fuera, bool):
        raise ValueError("resuelto_por_fuera tiene que ser true o false.")
    if por_fuera:
        return {"resuelto_por_fuera": True, "comentario": _validar_comentario(item, "resolverlo por fuera")}
    comentario = item.get("comentario")
    if comentario is None:
        return {}
    if not isinstance(comentario, str):
        raise ValueError("El comentario tiene que ser un texto.")
    return {"comentario": comentario.strip()} if comentario.strip() else {}


def _validar_comentario(item, decision):
    comentario = item.get("comentario")
    if not isinstance(comentario, str) or len(comentario.strip()) < LARGO_MIN_COMENTARIO:
        raise ValueError(
            f"Para {decision} hay que explicar el motivo en un comentario de al menos "
            f"{LARGO_MIN_COMENTARIO} caracteres."
        )
    return comentario.strip()


def validar_respuesta_humana(respuesta, tareas_humanas):
    """Exige {"decisiones": [{"posicion", "decision"}, ...]}, una por tarea.

    "modificar" lleva además "cambios" ({campo: valor nuevo}) y "comentario". "rechazar" puede
    llevar "resuelto_por_fuera": true (la persona se ocupa fuera del sistema), y entonces el
    comentario es obligatorio.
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
        elif decision == "rechazar":
            validada.update(_validar_rechazo(item))
        decisiones_validadas.append(validada)

    return {"decisiones_humanas": decisiones_validadas}
