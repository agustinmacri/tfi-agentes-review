from src.agente.estado import EstadoAgente
from src.agente.gemini import generar_propuestas


def analizar_reclamo_con_gemini(
    estado: EstadoAgente,
) -> dict:
    """
    Nodo de LangGraph que utiliza Gemini
    para generar propuestas de resolución.
    """

    # 1. Obtener el contexto del caso.
    contexto = estado["contexto_caso"]

    if contexto is None:
        raise ValueError("No se puede analizar un reclamo sin contexto")

    # 2. Consultar a Gemini.
    propuestas = generar_propuestas(contexto, feedback=estado.get("rechazos_previos", []))
        
    # 3. Devolver las propuestas al estado.
    return {"propuestas": propuestas}
