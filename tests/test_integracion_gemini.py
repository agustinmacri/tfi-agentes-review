from unittest.mock import patch

from src.agente.orquestador_gemini import crear_agente_gemini


def test_integracion_gemini_langgraph():
    """
    Prueba la integración entre LangGraph, Gemini y las políticas.

    Simulamos PostgreSQL y Gemini para evitar llamadas externas.
    Ejecutamos el orquestador y las políticas reales.
    """

    # 1. Contexto basado en un reclamo real de Olist.
    contexto = {
        "orders_missing": [],
        "as_of": "2018-04-08",
        "review": {
            "review_id": "58044bca115705a48fe0e00a21390c54",
            "score": 1,
            "message": "El producto no llegó en la fecha prevista.",
        },
        "orders": [
            {
                "order_id": "68e55ca79d04a79f20d4bfc0146f4b66",
                "order_status": "shipped",
                "estimated_delivery_date": "2018-04-06",
                "delivered_date": None,
            }
        ],
        "sellers": [
            {
                "seller_id": "634964b17796e64304cadf1ad3050fb7",
                "orders": 139,
                "delivered_orders": 119,
                "overdue_orders": 5,
                "seller_late_rate": 0.105,
                "platform_late_rate": 0.091,
                "reviews": 123,
                "seller_bad_review_rate": 0.187,
                "platform_bad_review_rate": 0.156,
                "recent_bad_reviews": [],
            }
        ],
    }

    # 2. Simulamos las propuestas generadas por Gemini.
    propuestas = [
        {
            "accion": "draft_customer_reply",
            "datos": {
                "tipo_reclamo": "demora",
                "justificacion": "El pedido todavía no fue entregado.",
                "texto_respuesta": "Lamentamos la demora en su pedido.",
            },
        },
        {
            "accion": "flag_seller",
            "datos": {
                "tipo_reclamo": "demora",
                "justificacion": "El vendedor registra demoras.",
                "metrica": "atraso",
                "seller_id": "634964b17796e64304cadf1ad3050fb7",
            },
        },
    ]

    # 3. Definimos el estado inicial de LangGraph.
    estado_inicial = {
        "id_resena": "58044bca115705a48fe0e00a21390c54",
        "contexto_caso": None,
        "accion_propuesta": None,
        "resultado_validacion": None,
    }

    # 4. Simulamos PostgreSQL y Gemini.
    with (
        patch(
            "src.agente.nodos.get_case_context",
            return_value=contexto,
        ) as mock_contexto,
        patch(
            "src.agente.nodo_gemini.generar_propuestas",
            return_value=propuestas,
        ) as mock_gemini,
    ):
        agente = crear_agente_gemini()

        # Ejecutamos LangGraph.
        resultado = agente.invoke(estado_inicial)

    # 5. Verificamos que se consultó el contexto.
    mock_contexto.assert_called_once_with(estado_inicial["id_resena"])

    # Verificamos que Gemini fue invocado una sola vez.
    mock_gemini.assert_called_once()

    # 6. Verificamos las propuestas generadas.
    assert len(resultado["propuestas"]) == 2

    # 7. Verificamos que ambas propuestas fueron validadas.
    assert len(resultado["resultados_validacion"]) == 2

    # 8. Comprobamos las decisiones concretas de las políticas.
    decisiones = {
        propuesta["accion"]: validacion.decision
        for propuesta, validacion in zip(
            resultado["propuestas"],
            resultado["resultados_validacion"],
        )
    }

    assert decisiones["draft_customer_reply"] == "permitida"
    assert decisiones["flag_seller"] == "rechazada"

    # 9. Recuperamos las tareas preparadas.
    tareas = resultado.get("tareas_despacho", [])

    # Solo debe existir una tarea.
    assert len(tareas) == 1

    # La única tarea corresponde a la acción permitida.
    assert tareas[0]["propuesta"]["accion"] == "draft_customer_reply"

    # Debe quedar pendiente de revisión humana.
    assert tareas[0]["estado"] == "pendiente_revision_humana"

    # 10. Comprobamos que ninguna acción rechazada
    # pueda avanzar al despacho.
    rechazadas = {
        propuesta["accion"]
        for propuesta, validacion in zip(
            resultado["propuestas"],
            resultado["resultados_validacion"],
        )
        if validacion.decision == "rechazada"
    }

    acciones_despacho = {tarea["propuesta"]["accion"] for tarea in tareas}

    assert rechazadas.isdisjoint(acciones_despacho)

    # 11. Todas las tareas deben estar permitidas.
    for tarea in tareas:
        assert tarea["resultado"].decision == "permitida"
        assert tarea["estado"] == "pendiente_revision_humana"
