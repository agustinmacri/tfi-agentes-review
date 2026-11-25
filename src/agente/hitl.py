
from langgraph.types import interrupt

def obtener_tareas_humanas(tareas):
    """Devuelve las tareas de despacho que requieren intervención humana."""
    return [
        tarea
        for tarea in tareas
        if tarea["ruta"] in ("aprobar", "escalar")
    ]

def revisar_tareas_humanas(estado):
    """Pausa el flujo cuando hay tareas que requieren revisión humana."""
    tareas_humanas = obtener_tareas_humanas(
        estado.get("tareas_despacho", [])
    )
    if not tareas_humanas:
        return {}

    datos_revision = {
        "tareas_humanas": [
            {
                "posicion": posicion,
                "ruta": tarea["ruta"],
                "motivo": tarea.get("motivo"),
                "propuesta": tarea.get("propuesta"),
            }
            for posicion, tarea in enumerate(tareas_humanas)
        ],
    }

    while True:
        respuesta = interrupt(datos_revision)
        try:
            return validar_respuesta_humana(respuesta, tareas_humanas)
        except ValueError as error:
            datos_revision = {**datos_revision, "error": str(error)}


def validar_respuesta_humana(respuesta, tareas_humanas):
    if not isinstance(respuesta, dict):
        raise ValueError("La respuesta humana debe ser un diccionario.")

    if "decisiones" in respuesta:
        decisiones = respuesta["decisiones"]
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

    decision = respuesta.get("decision")
    rutas = [tarea["ruta"] for tarea in tareas_humanas]

    if rutas == ["aprobar"]:
        decisiones_permitidas = ("aprobar", "rechazar")
    elif all(ruta == "escalar" for ruta in rutas):
        decisiones_permitidas = ("confirmar_escalamiento",)
    else:
        decisiones_permitidas = ()

    if decision not in decisiones_permitidas:
        raise ValueError("La decisión humana no corresponde a las tareas pendientes.")

    return {"decision_humana": decision}