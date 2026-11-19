from langgraph.graph import END

from src.agente.orquestador import crear_orquestador
from src.agente.nodo_gemini import analizar_reclamo_con_gemini
from src.agente.nodos import validar_politicas
from src.agente.despacho_gemini import preparar_despacho_gemini


def decidir_ruta_gemini(estado):
    """
    Decide si existen resultados de validación
    para continuar hacia el despacho.
    """

    resultados = estado.get("resultados_validacion", [])

    if not resultados:
        return "sin_resultados"

    return "con_resultados"


def crear_agente_gemini():
    """
    Integra Gemini, políticas y despacho seguro
    reutilizando el orquestador LangGraph del equipo.

    Flujo:
    1. Recuperar contexto del reclamo desde PostgreSQL.
    2. Analizar el reclamo con Gemini.
    3. Validar propuestas con las políticas de negocio.
    4. Preparar tareas para revisión humana.
    5. Finalizar sin ejecutar acciones comerciales.
    """

    return crear_orquestador(
        funcion_analisis=analizar_reclamo_con_gemini,
        funcion_validacion=validar_politicas,
        funcion_enrutamiento=decidir_ruta_gemini,
        mapa_rutas={
            "con_resultados": "preparar_despacho",
            "sin_resultados": END,
        },
        funcion_despacho=preparar_despacho_gemini,
    )


# Creamos el agente listo para ser invocado.
agente_gemini = crear_agente_gemini()
