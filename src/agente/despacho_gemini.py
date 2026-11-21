from src.agente.estado import EstadoAgente
from src.agente.nodos import asociar_propuestas_resultados


def preparar_despacho_gemini(estado: EstadoAgente) -> dict:
    """
    Prepara tareas para revisión humana.
    Las propuestas rechazadas no generan tareas ejecutables.
    """

    asociaciones = asociar_propuestas_resultados(estado)
    tareas = []

    for asociacion in asociaciones:
        resultado = asociacion["resultado"]

        # Solo avanzan las acciones expresamente permitidas.
        if resultado.decision != "permitida":
            continue

        tarea = {
            "indice": asociacion["indice"],
            "propuesta": asociacion["propuesta"],
            "resultado": resultado,
            "ruta": resultado.ruta,
            "estado": "pendiente_revision_humana",
        }

        tareas.append(tarea)

    return {"tareas_despacho": tareas}
