
from src.agente.orquestador import agente

from langgraph.graph import StateGraph, START, END
from src.agente.estado import EstadoAgente
from src.agente.nodos import escalar_caso, validar_politicas

import pytest
from src.agente.nodos import decidir_tras_validacion, preparar_despacho
from src.politicas.parametros import MAX_REINTENTOS
from src.politicas.resultado import permitida, requiere_aprobacion, rechazada, informacion_insuficiente
from src.agente.orquestador import crear_orquestador


def test_resena_inexistente():
    # Preparamos un identificador que no existe en Olist.
    estado_inicial = {
        "id_resena": "RESENA_INEXISTENTE",
        "contexto_caso": None,
    }

    # Ejecutamos el orquestador completo.
    estado_final = agente.invoke(estado_inicial)

    # No se encontró información del reclamo.
    assert estado_final["contexto_caso"] is None

    # El análisis y la validación no se ejecutaron.
    assert "resultados_validacion" not in estado_final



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
    )

    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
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

    agente_prueba = crear_orquestador(funcion_analisis=analizador_de_prueba)

    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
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
                decision="requiere_aprobacion",
                ruta="aprobar",
                politica_id="POL-01.TOPE",
                motivo="Reembolso admitido; requiere aprobación humana."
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
    assert tareas[0]["ruta"] == "aprobar"
    assert tareas[0]["estado"] == "pendiente"

    assert tareas[1]["indice"] == 1
    assert tareas[1]["propuesta"]["accion"] == "escalate_to_human"
    assert tareas[1]["ruta"] == "escalar"
    assert tareas[1]["estado"] == "pendiente"

    assert tareas[0]["resultado"].politica_id == "POL-01.TOPE"
    assert tareas[1]["resultado"].politica_id == "POL-05"


def _analizador_que_agota_reintentos(estado):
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
                    "item_ids": [],
                },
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
                    ),
                },
            },
        ],
    }


def test_loop_agota_reintentos_y_escala():
    agente_prueba = crear_orquestador(
        funcion_analisis=_analizador_que_agota_reintentos,
    )

    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
    }

    estado_final = agente_prueba.invoke(estado_inicial)
    tareas = estado_final["tareas_despacho"]

    assert estado_final["intentos"] == 3
    assert len(estado_final["rechazos_previos"]) == 3
    assert estado_final["stop_reason"] == "max_reintentos"

    tareas = estado_final["tareas_despacho"]
    assert len(tareas) == 1
    assert tareas[0]["ruta"] == "escalar"
    assert tareas[0]["motivo"] == "reintentos_agotados"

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
        "propuestas": [{"accion": "issue_refund", "datos": {}},
                       {"accion": "draft_customer_reply", "datos": {}}],
    }

    cambios = escalar_caso(estado)
    tareas = cambios["tareas_despacho"]

    assert cambios["stop_reason"] == "max_reintentos"
    assert len(tareas) == 1
    assert tareas[0]["ruta"] == "escalar"
    assert tareas[0]["motivo"] == "reintentos_agotados"
    assert tareas[0]["rechazos_previos"] == rechazos
    assert tareas[0]["propuestas"] == estado["propuestas"]
    assert tareas[0]["resultados"] == estado["resultados_validacion"]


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





def test_loop_corrige_en_el_segundo_intento():
    ID_RESENA = "00397dc753e8c52a2dd4d73a20b88ae7"

    def llm_falso(estado):
        order_id = estado["contexto_caso"]["orders"][0]["order_id"]

        if estado.get("intentos", 0) == 0:
            # Lap 1: total refund WITH item_ids → T4 rejects it
            return {"propuestas": [{
                "accion": "issue_refund",
                "datos": {
                    "tipo_reclamo": "no_recibido",
                    "justificacion": "El cliente dice que el pedido no llegó todavía.",
                    "order_id": order_id,
                    "tipo_reembolso": "total",
                    "item_ids": [1],
                },
            }]}

        # Lap 2: just a reply → allowed
        return {"propuestas": [{
            "accion": "draft_customer_reply",
            "datos": {
                "tipo_reclamo": "no_recibido",
                "justificacion": "Responder al cliente sobre el estado del pedido.",
                "texto_respuesta": "Olá! Estamos verificando o status do seu pedido.",
            },
        }]}

    agente = crear_orquestador(funcion_analisis=llm_falso)
    final = agente.invoke({"id_resena": ID_RESENA, "contexto_caso": None})

    assert final["intentos"] == 2
    assert len(final["rechazos_previos"]) == 1
    assert final["rechazos_previos"][0]["politica_id"] == "POL-01.T4"
    assert len(final["tareas_despacho"]) == 1
    assert final["tareas_despacho"][0]["ruta"] == "registrar"
    assert final["stop_reason"] == "final"


def test_preparar_despacho_no_acepta_rechazos():
    estado = {
        "propuestas": [{"accion": "issue_refund", "datos": {}}],
         "resultados_validacion": [rechazada("POL-01.T1", "Atraso insuficiente")],
    }

    with pytest.raises(ValueError, match="rechazar"):
        preparar_despacho(estado)


def test_escalar_caso_mixto_cuenta_como_max_reintentos():
    rechazos = [
        {"intento": 1, "accion": "issue_refund", "politica_id": "POL-01.T4", "motivo": "..."},
        {"intento": 2, "accion": "issue_refund", "politica_id": "POL-01.T4", "motivo": "..."},
        {"intento": 3, "accion": "ninguna", "politica_id": "SIN_PROPUESTAS", "motivo": "..."},
    ]
    estado = {"resultados_validacion": [], "rechazos_previos": rechazos}

    cambios = escalar_caso(estado)

    assert cambios["stop_reason"] == "max_reintentos"

RESUELTO_POR_FUERA = {
    "posicion": 0, "decision": "rechazar", "resuelto_por_fuera": True,
    "comentario": "Llamé al cliente y lo resuelvo por fuera del sistema.",
}


def _crear_checkpointer_hitl():
    from langgraph.checkpoint.memory import InMemorySaver
    from src.agente.hitl import crear_serializador

    return InMemorySaver(serde=crear_serializador())


def test_hitl_pausa_el_grafo_al_escalar_por_reintentos_agotados():

    agente_prueba = crear_orquestador(
        funcion_analisis=_analizador_que_agota_reintentos,
        checkpointer=_crear_checkpointer_hitl(),
    )
    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
    }
    config = {"configurable": {"thread_id": "hitl-escalamiento"}}

    resultado = agente_prueba.invoke(estado_inicial, config=config)

    assert agente_prueba.get_state(config).next == ("revisar_tareas_humanas",)

    interrupciones = resultado.get("__interrupt__", ())
    assert len(interrupciones) == 1

    tareas_humanas = interrupciones[0].value["tareas_humanas"]
    assert len(tareas_humanas) == 1
    assert tareas_humanas[0]["ruta"] == "escalar"
    assert tareas_humanas[0]["motivo_escalamiento"] == "reintentos_agotados"
    assert len(tareas_humanas[0]["rechazos_previos"]) == 3
    assert [p["accion"] for p in tareas_humanas[0]["propuestas"]] == [
        "issue_refund",
        "escalate_to_human",
    ]

def test_hitl_reanuda_el_grafo_desde_el_checkpoint():
    from langgraph.types import Command

    llamadas_al_analizador = 0

    def analizar(estado):
        nonlocal llamadas_al_analizador
        llamadas_al_analizador += 1
        return _analizador_que_agota_reintentos(estado)

    agente_prueba = crear_orquestador(
        funcion_analisis=analizar,
        checkpointer=_crear_checkpointer_hitl(),
    )
    config = {"configurable": {"thread_id": "hitl-reanudacion"}}
    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
    }

    pausado = agente_prueba.invoke(estado_inicial, config=config)
    assert len(pausado.get("__interrupt__", ())) == 1
    assert llamadas_al_analizador == 3

    resultado = agente_prueba.invoke(
        Command(resume={"decisiones": [RESUELTO_POR_FUERA]}),
        config=config,
    )

    assert agente_prueba.get_state(config).next == ()
    assert resultado["stop_reason"] == "max_reintentos"
    assert resultado["tareas_despacho"][0]["ruta"] == "escalar"
    assert llamadas_al_analizador == 3
    assert agente_prueba.get_state(config).values["decisiones_humanas"] == [RESUELTO_POR_FUERA]
    assert resultado["tareas_despacho"][0]["estado"] == "rechazada"


def test_hitl_permite_corregir_una_decision_invalida():
    from langgraph.types import Command

    agente_prueba = crear_orquestador(
        funcion_analisis=_analizador_que_agota_reintentos,
        checkpointer=_crear_checkpointer_hitl(),
    )
    config = {"configurable": {"thread_id": "hitl-corregir-decision"}}
    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
    }

    pausado = agente_prueba.invoke(estado_inicial, config=config)
    assert len(pausado.get("__interrupt__", ())) == 1

    segunda_pausa = agente_prueba.invoke(
        Command(resume={"decisiones": [{"posicion": 0, "decision": "aprobar"}]}),
        config=config,
    )

    interrupciones = segunda_pausa.get("__interrupt__", ())
    assert len(interrupciones) == 1
    assert interrupciones[0].value["error"]
    assert interrupciones[0].value["tareas_humanas"][0]["ruta"] == "escalar"
    assert "decisiones_humanas" not in agente_prueba.get_state(config).values

    agente_prueba.invoke(
        Command(resume={"decisiones": [RESUELTO_POR_FUERA]}),
        config=config,
    )

    checkpoint = agente_prueba.get_state(config)
    assert checkpoint.next == ()
    assert checkpoint.values["decisiones_humanas"][0]["decision"] == "rechazar"

def test_checkpointer_sin_revision_humana_no_pausa():
    agente_prueba = crear_orquestador(
        funcion_analisis=_analizador_que_agota_reintentos,
        checkpointer=_crear_checkpointer_hitl(),
        revision_humana=False,
    )
    config = {"configurable": {"thread_id": "sin-revision"}}
    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
    }

    resultado = agente_prueba.invoke(estado_inicial, config=config)

    assert "__interrupt__" not in resultado
    assert agente_prueba.get_state(config).next == ()
    assert resultado["stop_reason"] == "max_reintentos"


def test_revision_humana_sin_checkpointer_falla():
    with pytest.raises(ValueError, match="checkpointer"):
        crear_orquestador(revision_humana=True)


def test_hitl_reanuda_desde_una_nueva_conexion_postgres():
    import os
    from uuid import uuid4

    from langgraph.types import Command

    from src.agente.hitl import abrir_checkpointer_postgres

    dsn = os.environ.get("HITL_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("Definí HITL_TEST_POSTGRES_DSN para probar PostgreSQL.")

    config = {"configurable": {"thread_id": f"hitl-postgres-{uuid4()}"}}
    estado_inicial = {
        "id_resena": "00397dc753e8c52a2dd4d73a20b88ae7",
        "contexto_caso": None,
    }

    with abrir_checkpointer_postgres(dsn) as checkpointer:
        checkpointer.setup()
        agente = crear_orquestador(
            funcion_analisis=_analizador_que_agota_reintentos,
            checkpointer=checkpointer,
        )
        pausado = agente.invoke(estado_inicial, config=config)
        assert len(pausado.get("__interrupt__", ())) == 1

    with abrir_checkpointer_postgres(dsn) as checkpointer:
        agente = crear_orquestador(
            funcion_analisis=_analizador_que_agota_reintentos,
            checkpointer=checkpointer,
        )
        assert agente.get_state(config).next == ("revisar_tareas_humanas",)

        agente.invoke(
            Command(resume={"decisiones": [RESUELTO_POR_FUERA]}),
            config=config,
        )

        checkpoint = agente.get_state(config)
        assert checkpoint.next == ()
        assert checkpoint.values["decisiones_humanas"][0]["decision"] == "rechazar"


def test_con_persistencia_el_grafo_guarda_antes_y_despues_de_la_revision():
    from langgraph.checkpoint.memory import InMemorySaver

    grafo = crear_orquestador(checkpointer=InMemorySaver(), persistir=True).get_graph()
    flechas = {(flecha.source, flecha.target) for flecha in grafo.edges}

    assert ("preparar_despacho", "registrar_propuestas") in flechas
    assert ("escalar_caso", "registrar_propuestas") in flechas
    assert ("registrar_propuestas", "revisar_tareas_humanas") in flechas
    assert ("revisar_tareas_humanas", "registrar_decisiones") in flechas
    assert ("registrar_decisiones", "__end__") in flechas


def test_sin_persistencia_el_grafo_no_toca_la_base():
    nodos = set(crear_orquestador().get_graph().nodes)

    assert not {"registrar_propuestas", "registrar_decisiones"} & nodos


def _analizador_solo_respuesta(estado):
    return {"propuestas": [{"accion": "draft_customer_reply", "datos": {
        "tipo_reclamo": "no_recibido",
        "justificacion": "Avisar al cliente que se está revisando el pedido.",
        "texto_respuesta": "Olá! Sentimos muito. Estamos verificando o seu pedido.",
    }}]}


def test_un_caso_automatico_no_pasa_por_la_revision_humana():
    agente_prueba = crear_orquestador(funcion_analisis=_analizador_solo_respuesta,
                                      checkpointer=_crear_checkpointer_hitl())
    config = {"configurable": {"thread_id": "automatico"}}

    nodos = [nodo for paso in agente_prueba.stream(
        {"id_resena": "00397dc753e8c52a2dd4d73a20b88ae7", "contexto_caso": None}, config, stream_mode="updates")
        for nodo in paso]

    assert "revisar_tareas_humanas" not in nodos
    assert "__interrupt__" not in nodos
    assert agente_prueba.get_state(config).next == ()


def test_el_grafo_muestra_los_dos_caminos_despues_de_la_politica():
    from langgraph.checkpoint.memory import InMemorySaver

    grafo = crear_orquestador(checkpointer=InMemorySaver(), persistir=True).get_graph()
    flechas = {(flecha.source, flecha.target): flecha for flecha in grafo.edges}

    revision = flechas[("registrar_propuestas", "revisar_tareas_humanas")]
    automatico = flechas[("registrar_propuestas", "__end__")]
    assert revision.conditional and revision.data == "hay_para_revisar"
    assert automatico.conditional and automatico.data == "automatico"
