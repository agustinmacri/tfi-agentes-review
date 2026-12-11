
from langgraph.graph import StateGraph, START, END

from src.agente.estado import EstadoAgente
from src.agente.observabilidad import instrumentar_nodo

from src.agente.hitl import decidir_si_hay_revision, revisar_tareas_humanas
from src.agente.persistencia import nodo_registrar_decisiones, nodo_registrar_propuestas

from src.agente.nodos import (
    cargar_contexto,
    analizar_reclamo,
    validar_politicas,
    preparar_despacho,
    escalar_caso,
    decidir_segun_contexto,
    decidir_tras_validacion,
)


def crear_orquestador(funcion_analisis=analizar_reclamo, *, checkpointer=None, revision_humana=None, persistir=False):
    # Por defecto hay revisión humana si hay checkpointer; la pausa necesita dónde guardar el caso.
    if revision_humana is None:
        revision_humana = checkpointer is not None
    if revision_humana and checkpointer is None:
        raise ValueError("La revisión humana necesita un checkpointer para pausar y reanudar.")

    grafo = StateGraph(EstadoAgente)

    # Nodos
    grafo.add_node("cargar_contexto", instrumentar_nodo("cargar_contexto", cargar_contexto))
    grafo.add_node("analizar_reclamo", instrumentar_nodo("analizar_reclamo", funcion_analisis))
    grafo.add_node("validar_politicas", instrumentar_nodo("validar_politicas", validar_politicas))
    grafo.add_node("preparar_despacho", instrumentar_nodo("preparar_despacho", preparar_despacho))
    grafo.add_node("escalar_caso", instrumentar_nodo("escalar_caso", escalar_caso))

    # Las flechas
    grafo.add_edge(START, "cargar_contexto")
    grafo.add_conditional_edges("cargar_contexto", decidir_segun_contexto, {
        "contexto_disponible": "analizar_reclamo",
        "resena_inexistente": END,
    })
    grafo.add_edge("analizar_reclamo", "validar_politicas")
    grafo.add_conditional_edges("validar_politicas", decidir_tras_validacion, {
        "reintentar": "analizar_reclamo",          # ← El loop de vuelta
        "despachar": "preparar_despacho",
        "agotado": "escalar_caso",
    })

    # Después de la política: guardar las propuestas (opcional) y, si hay algo para una persona,
    # la revisión humana (opcional). Lo que no necesita a nadie termina ahí.
    origenes = ["preparar_despacho", "escalar_caso"]
    if persistir:
        grafo.add_node("registrar_propuestas", instrumentar_nodo("registrar_propuestas", nodo_registrar_propuestas))
        for origen in origenes:
            grafo.add_edge(origen, "registrar_propuestas")
        origenes = ["registrar_propuestas"]

    if not revision_humana:
        for origen in origenes:
            grafo.add_edge(origen, END)
        return grafo.compile(checkpointer=checkpointer)

    grafo.add_node("revisar_tareas_humanas", instrumentar_nodo("revisar_tareas_humanas", revisar_tareas_humanas))
    for origen in origenes:
        grafo.add_conditional_edges(origen, decidir_si_hay_revision, {
            "hay_para_revisar": "revisar_tareas_humanas",
            "automatico": END,
        })
    if persistir:
        # Las decisiones se guardan en un nodo aparte: revisar_tareas_humanas se repite al reanudar.
        grafo.add_node("registrar_decisiones", instrumentar_nodo("registrar_decisiones", nodo_registrar_decisiones))
        grafo.add_edge("revisar_tareas_humanas", "registrar_decisiones")
        grafo.add_edge("registrar_decisiones", END)
    else:
        grafo.add_edge("revisar_tareas_humanas", END)

    return grafo.compile(checkpointer=checkpointer)


# Creamos la instancia principal del orquestador.
agente = crear_orquestador()


if __name__ == "__main__":

    # Preparamos el estado inicial del reclamo.
    estado_inicial: EstadoAgente = {
        "id_resena": "REV001",
        "contexto_caso": None,
    }

    # Ejecutamos el grafo y observamos cada actualización.
    for actualizacion in agente.stream(
        estado_inicial,
        stream_mode="updates"
    ):
        print("Actualización del estado:")
        print(actualizacion)




