from src.agente.orquestador import crear_orquestador
from src.agente.nodo_gemini import analizar_reclamo_con_gemini


def crear_agente_gemini(checkpointer=None, revision_humana=None):
    """Grafo del equipo con Gemini como analizador. Con checkpointer, pausa para la revisión humana."""
    return crear_orquestador(
        funcion_analisis=analizar_reclamo_con_gemini,
        checkpointer=checkpointer,
        revision_humana=revision_humana,
    )


agente_gemini = crear_agente_gemini()
