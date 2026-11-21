
from src.agente.orquestador import agente

from langgraph.graph import StateGraph, START, END
from src.agente.estado import EstadoAgente
from src.agente.nodos import validar_propuesta, decidir_siguiente_paso, escalar_caso, validar_politicas

import pytest
from src.agente.nodos import decidir_tras_validacion
from src.politicas.parametros import MAX_REINTENTOS
from src.politicas.resultado import permitida, requiere_aprobacion, rechazada, informacion_insuficiente


def test_reclamo_con_propuesta_valida():
    # Utilizamos una reseña real del dataset Olist.
    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None
    }

    # Ejecutamos el workflow completo con LangGraph.
    estado_final = agente.invoke(estado_inicial)

    # Verificamos que se haya recuperado el contexto real.
    contexto = estado_final["contexto_caso"]

    assert contexto is not None
    assert contexto["review"]["score"] == 1

    # El pedido todavía estaba en camino cuando se escribió la reseña.
    assert contexto["orders"][0]["order_status"] == "shipped"

    # Verificamos la propuesta simulada y su validación básica.
    assert estado_final["accion_propuesta"] == "issue_refund"
    assert estado_final["resultado_validacion"] is True



def test_reclamo_con_propuesta_invalida():

    # Simulamos una propuesta incorrecta del LLM.
    def proponer_accion_invalida(estado: EstadoAgente) -> dict:
        return {"accion_propuesta": "accion_inexistente"}

    # Construimos un grafo reducido para la prueba.
    grafo = StateGraph(EstadoAgente)

    grafo.add_node("proponer_accion", proponer_accion_invalida)
    grafo.add_node("validar_propuesta", validar_propuesta)

    grafo.add_edge(START, "proponer_accion")
    grafo.add_edge("proponer_accion", "validar_propuesta")

    grafo.add_conditional_edges(
        "validar_propuesta",
        decidir_siguiente_paso,
        {
            "propuesta_valida": END,
            "propuesta_invalida": END
        }
    )

    agente_prueba = grafo.compile()

    estado_inicial: EstadoAgente = {
        "id_resena": "REV001",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None
    }

    estado_final = agente_prueba.invoke(estado_inicial)

    assert estado_final["accion_propuesta"] == "accion_inexistente"
    assert estado_final["resultado_validacion"] is False


def test_resena_inexistente():
    # Preparamos un identificador que no existe en Olist.
    estado_inicial = {
        "id_resena": "RESENA_INEXISTENTE",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None
    }

    # Ejecutamos el orquestador completo.
    estado_final = agente.invoke(estado_inicial)

    # No se encontró información del reclamo.
    assert estado_final["contexto_caso"] is None

    # El análisis y la validación no se ejecutaron.
    assert estado_final["accion_propuesta"] is None
    assert estado_final["resultado_validacion"] is None



def test_validar_politicas_con_contexto_real():
    from src.context import get_case_context
    from src.agente.nodos import validar_politicas

    # Recuperamos una reseña real de Olist.
    contexto = get_case_context(
        "00397dc753e8c52a2dd4d73a20b88ae7"
    )

    # Preparamos una propuesta compatible con Pydantic.
    propuestas = [
        {
            "accion": "escalate_to_human",
            "datos": {
                "tipo_reclamo": "no_recibido",
                "justificacion": (
                    "El pedido estaba demorado y el cliente "
                    "informa que no lo recibio."
                ),
                "motivo": "reclamo_ambiguo",
                "pendiente_de_verificar": (
                    "Confirmar el estado actual de la entrega."
                )
            }
        }
    ]

    estado = {
        "contexto_caso": contexto,
        "propuestas": propuestas
    }

    # Ejecutamos nuestro nodo de políticas.
    actualizacion = validar_politicas(estado)

    # Comprobamos la decisión devuelta por Agustín.
    resultados = actualizacion["resultados_validacion"]

    assert len(resultados) == 1
    assert resultados[0].decision == "permitida"
    assert resultados[0].ruta == "escalar"
    assert resultados[0].politica_id == "POL-05"


def test_identificar_rutas_politicas():
    from src.agente.nodos import identificar_rutas_politicas
    from src.politicas.resultado import permitida, requiere_aprobacion, rechazada

    estado = {
        "resultados_validacion": [
            permitida("TEST-01", "Acción permitida"),
            requiere_aprobacion("TEST-02", "Requiere autorización"),
            rechazada("TEST-03", "Acción rechazada"),
            permitida("TEST-04", "Otra acción permitida")
        ]
    }

    rutas = identificar_rutas_politicas(estado)

    assert rutas == ["aprobar", "rechazar", "registrar"]


def test_asociar_propuestas_resultados():
    from src.agente.nodos import asociar_propuestas_resultados
    from src.politicas.resultado import permitida, requiere_aprobacion

    estado = {
        "propuestas": [
            {"accion": "issue_refund"},
            {"accion": "draft_customer_reply"}
        ],
        "resultados_validacion": [
            requiere_aprobacion("POL-01", "Requiere autorización"),
            permitida("POL-04", "Respuesta permitida")
        ]
    }

    asociaciones = asociar_propuestas_resultados(estado)

    assert len(asociaciones) == 2
    assert asociaciones[0]["propuesta"]["accion"] == "issue_refund"
    assert asociaciones[0]["resultado"].ruta == "aprobar"
    assert asociaciones[1]["propuesta"]["accion"] == "draft_customer_reply"
    assert asociaciones[1]["resultado"].ruta == "registrar"


def test_asociar_propuestas_cantidades_distintas():
    import pytest

    from src.agente.nodos import asociar_propuestas_resultados
    from src.politicas.resultado import permitida

    estado = {
        "propuestas": [
            {"accion": "issue_refund"},
            {"accion": "draft_customer_reply"}
        ],
        "resultados_validacion": [
            permitida("TEST-01", "Acción permitida")
        ]
    }

    with pytest.raises(ValueError, match="cantidad"):
        asociar_propuestas_resultados(estado)




def test_orquestador_con_politicas_reales():
    from langgraph.graph import END
    from src.agente.orquestador import crear_orquestador
    from src.agente.nodos import validar_politicas

    # Simulamos la salida estructurada de Gemini.
    def analizador_de_prueba(estado):
        return {
            "propuestas": [
                {
                    "accion": "escalate_to_human",
                    "datos": {
                        "tipo_reclamo": "no_recibido",
                        "justificacion": (
                            "El pedido estaba demorado y el cliente "
                            "informa que no lo recibio."
                        ),
                        "motivo": "reclamo_ambiguo",
                        "pendiente_de_verificar": (
                            "Confirmar el estado actual de la entrega."
                        )
                    }
                }
            ]
        }

    # Esta ruta es temporal: termina después de validar.
    def finalizar_validacion(estado):
        return "validacion_completada"

    agente_prueba = crear_orquestador(
        funcion_analisis=analizador_de_prueba,
        funcion_validacion=validar_politicas,
        funcion_enrutamiento=finalizar_validacion,
        mapa_rutas={"validacion_completada": END}
    )

    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None
    }

    estado_final = agente_prueba.invoke(estado_inicial)

    # Verificamos las propuestas y las políticas.
    assert len(estado_final["propuestas"]) == 1

    resultado = estado_final["resultados_validacion"][0]

    assert resultado.decision == "permitida"
    assert resultado.ruta == "escalar"
    assert resultado.politica_id == "POL-05"


def test_orquestador_con_multiples_propuestas():
    from langgraph.graph import END
    from src.agente.orquestador import crear_orquestador
    from src.agente.nodos import (
        validar_politicas,
        asociar_propuestas_resultados
    )

    def analizador_de_prueba(estado):
        return {
            "propuestas": [
                {
                    "accion": "issue_refund",
                    "datos": {
                        "tipo_reclamo": "no_recibido",
                        "justificacion": (
                            "El cliente informa que no recibió "
                            "el pedido y solicita una solución."
                        ),
                        "order_id": "543ab3128139efe78bf5e8006ae25087",
                        "tipo_reembolso": "total",
                        "item_ids": []
                    }
                },
                {
                    "accion": "escalate_to_human",
                    "datos": {
                        "tipo_reclamo": "no_recibido",
                        "justificacion": (
                            "El pedido está demorado y requiere "
                            "verificar su situación."
                        ),
                        "motivo": "reclamo_ambiguo",
                        "pendiente_de_verificar": (
                            "Confirmar el estado de la entrega "
                            "con el transportista."
                        )
                    }
                }
            ]
        }

    def finalizar_validacion(estado):
        return "validacion_completada"

    agente_prueba = crear_orquestador(
        funcion_analisis=analizador_de_prueba,
        funcion_validacion=validar_politicas,
        funcion_enrutamiento=finalizar_validacion,
        mapa_rutas={"validacion_completada": END}
    )

    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None
    }

    estado_final = agente_prueba.invoke(estado_inicial)

    asociaciones = asociar_propuestas_resultados(estado_final)

    assert len(asociaciones) == 2

    assert asociaciones[0]["propuesta"]["accion"] == "issue_refund"
    assert asociaciones[0]["resultado"].decision == "rechazada"
    assert asociaciones[0]["resultado"].ruta == "rechazar"
    assert asociaciones[0]["resultado"].politica_id == "POL-01.T1"

    assert asociaciones[1]["propuesta"]["accion"] == "escalate_to_human"
    assert asociaciones[1]["resultado"].decision == "permitida"
    assert asociaciones[1]["resultado"].ruta == "escalar"
    assert asociaciones[1]["resultado"].politica_id == "POL-05"



def test_preparar_despacho_multipropuesta():
    from src.agente.nodos import preparar_despacho
    from src.politicas.resultado import Resultado

    estado = {
        "propuestas": [
            {"accion": "issue_refund", "datos": {}},
            {"accion": "escalate_to_human", "datos": {}}
        ],
        "resultados_validacion": [
            Resultado(
                decision="rechazada",
                ruta="rechazar",
                politica_id="POL-01.T1",
                motivo="Atraso insuficiente"
            ),
            Resultado(
                decision="permitida",
                ruta="escalar",
                politica_id="POL-05",
                motivo="Requiere intervención humana"
            )
        ]
    }

    actualizacion = preparar_despacho(estado)
    tareas = actualizacion["tareas_despacho"]

    assert len(tareas) == 2

    assert tareas[0]["indice"] == 0
    assert tareas[0]["propuesta"]["accion"] == "issue_refund"
    assert tareas[0]["ruta"] == "rechazar"
    assert tareas[0]["estado"] == "pendiente"

    assert tareas[1]["indice"] == 1
    assert tareas[1]["propuesta"]["accion"] == "escalate_to_human"
    assert tareas[1]["ruta"] == "escalar"
    assert tareas[1]["estado"] == "pendiente"

    assert tareas[0]["resultado"].politica_id == "POL-01.T1"
    assert tareas[1]["resultado"].politica_id == "POL-05"


def test_orquestador_con_despachador():
    from src.agente.orquestador import crear_orquestador
    from src.agente.nodos import validar_politicas, preparar_despacho

    def analizador_de_prueba(estado):
        return {
            "propuestas": [
                {
                    "accion": "issue_refund",
                    "datos": {
                        "tipo_reclamo": "no_recibido",
                        "justificacion": (
                            "El cliente informa que no recibió "
                            "el pedido y solicita una solución."
                        ),
                        "order_id": "543ab3128139efe78bf5e8006ae25087",
                        "tipo_reembolso": "total",
                        "item_ids": []
                    }
                },
                {
                    "accion": "escalate_to_human",
                    "datos": {
                        "tipo_reclamo": "no_recibido",
                        "justificacion": (
                            "El pedido está demorado y requiere "
                            "verificar su situación."
                        ),
                        "motivo": "reclamo_ambiguo",
                        "pendiente_de_verificar": (
                            "Confirmar el estado de la entrega "
                            "con el transportista."
                        )
                    }
                }
            ]
        }

    def finalizar_validacion(estado):
        return "validacion_completada"

    agente_prueba = crear_orquestador(
        funcion_analisis=analizador_de_prueba,
        funcion_validacion=validar_politicas,
        funcion_enrutamiento=finalizar_validacion,
        mapa_rutas={
            "validacion_completada": "preparar_despacho"
        },
        funcion_despacho=preparar_despacho
    )

    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None
    }

    estado_final = agente_prueba.invoke(estado_inicial)
    tareas = estado_final["tareas_despacho"]

    assert len(tareas) == 2

    assert tareas[0]["propuesta"]["accion"] == "issue_refund"
    assert tareas[0]["resultado"].decision == "rechazada"
    assert tareas[0]["ruta"] == "rechazar"

    assert tareas[1]["propuesta"]["accion"] == "escalate_to_human"
    assert tareas[1]["resultado"].decision == "permitida"
    assert tareas[1]["ruta"] == "escalar"

    assert all(tarea["estado"] == "pendiente" for tarea in tareas)



@pytest.mark.parametrize("resultados, intentos, esperado", [
    ([permitida("POL-04", "ok")],              1, "despachar"),
    ([requiere_aprobacion("POL-01.TOPE", "ok"), permitida("POL-04", "ok")], 1, "despachar"),
    ([informacion_insuficiente("POL-01.T2", "motivo")], 1, "despachar"),
    ([rechazada("POL-01.T4", "motivo")], 1, "reintentar"),
    ([rechazada("POL-01.T4", "motivo")], MAX_REINTENTOS, "reintentar"),
    ([rechazada("POL-01.T4", "motivo")], MAX_REINTENTOS + 1, "agotado"),
    ([], 1, "reintentar"),
    ([], MAX_REINTENTOS + 1 , "agotado"),
    ([rechazada("POL-01.T4", "motivo"), permitida("POL-04", "ok")], 1, "reintentar"),   # aunque haya una permitida, hay un rechazo
    ([rechazada("POL-01.T3", "motivo", escalar=True)], 1, "despachar"),                  # escalación de rechazo → no se reintenta
])
def test_decidir_tras_validacion(resultados, intentos, esperado):
    estado = {"resultados_validacion": resultados, "intentos": intentos}
    assert decidir_tras_validacion(estado) == esperado


def test_escalar_caso_por_rechazos():
    rechazos = [
        {"intento": 1, "accion": "issue_refund", "politica_id": "POL-01.T4", "motivo": "..."},
        {"intento": 2, "accion": "reship_items", "politica_id": "POL-02.R4", "motivo": "..."},
        {"intento": 3, "accion": "draft_customer_reply", "politica_id": "POL-04.D2", "motivo": "..."},

    ]
    estado = {
        "resultados_validacion":  [rechazada("POL-01.T4", "motivo"), permitida("POL-04", "ok")],
        "rechazos_previos": rechazos,
    }

    cambios = escalar_caso(estado)
    tareas = cambios["tareas_despacho"]

    assert cambios["stop_reason"] == "max_reintentos"
    assert len(tareas) == 1
    assert tareas[0]["ruta"] == "escalar"
    assert tareas[0]["motivo"] == "reintentos_agotados"
    assert tareas[0]["rechazos_previos"] == rechazos


def test_escalar_caso_sin_propuestas():
    estado = {"resultados_validacion": [], "rechazos_previos": []}

    cambios = escalar_caso(estado)
    tareas = cambios["tareas_despacho"]

    assert cambios["stop_reason"] == "sin_propuestas"
    assert len(tareas) == 1
    assert tareas[0]["ruta"] == "escalar"


def test_validar_politicas_registra_rechazos(monkeypatch):
    resultados = [rechazada("POL-01.T4", "motivo T4"), permitida("POL-04", "ok")]
    monkeypatch.setattr("src.agente.nodos.validar_caso", lambda propuestas, contexto: resultados)

    estado = {
        "contexto_caso": {},
        "propuestas": [{"accion": "issue_refund", "datos": {}},
                       {"accion": "draft_customer_reply", "datos": {}}],
    }

    cambios = validar_politicas(estado)

    assert cambios["intentos"] == 1
    assert cambios["rechazos_previos"] == [{"intento": 1, "accion": "issue_refund", "politica_id": "POL-01.T4", "motivo": "motivo T4"}]


def test_validar_politicas_sin_rechazos_nuevos(monkeypatch):
    resultados = [requiere_aprobacion("POL-01.TOPE", "ok"), permitida("POL-04", "ok")]
    monkeypatch.setattr("src.agente.nodos.validar_caso", lambda propuestas, contexto: resultados)

    estado = {
        "contexto_caso": {},
        "intentos": 1,
        "propuestas": [{"accion": "issue_refund", "datos": {}},
                       {"accion": "draft_customer_reply", "datos": {}}],
    }

    cambios = validar_politicas(estado)

    assert cambios["intentos"] == 2
    assert cambios["rechazos_previos"] == []


def test_validar_politicas_sin_propuestas(monkeypatch):
    resultados = []
    monkeypatch.setattr("src.agente.nodos.validar_caso", lambda propuestas, contexto: resultados)

    estado = {
        "contexto_caso": {},
        "intentos": 1,
        "propuestas": [],
    }

    cambios = validar_politicas(estado)

    assert cambios["intentos"] == 2
    assert len(cambios["rechazos_previos"]) == 1 
    nota = cambios["rechazos_previos"][0]
    assert nota["accion"] == "ninguna"
    assert nota["politica_id"] == "SIN_PROPUESTAS"