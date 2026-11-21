from src.agente.orquestador import crear_orquestador
from src.agente.nodo_gemini import analizar_reclamo_con_gemini


def crear_agente_gemini():
    """Grafo del equipo con Gemini como analizador."""
    return crear_orquestador(funcion_analisis=analizar_reclamo_con_gemini)


agente_gemini = crear_agente_gemini()