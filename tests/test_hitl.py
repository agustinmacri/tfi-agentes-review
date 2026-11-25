import pytest
import src.agente.hitl as hitl


from src.agente.hitl import obtener_tareas_humanas


def test_obtener_tareas_humanas_selecciona_aprobaciones_y_escalamientos():
    tarea_registrar = {"ruta": "registrar", "estado": "pendiente"}
    tarea_aprobar = {"ruta": "aprobar", "estado": "pendiente"}
    tarea_rechazar = {"ruta": "rechazar", "estado": "pendiente"}
    tarea_escalar = {"ruta": "escalar", "estado": "pendiente"}

    tareas = [tarea_registrar, tarea_aprobar, tarea_rechazar, tarea_escalar]

    tareas_humanas = obtener_tareas_humanas(tareas)

    assert tareas_humanas == [tarea_aprobar, tarea_escalar]

@pytest.mark.parametrize("decision", ["aprobar", "rechazar"])
def test_revisar_tarea_de_aprobacion_registra_decision(monkeypatch, decision):
    def responder_revision(_datos_para_revision):
        return {"decision": decision}

    monkeypatch.setattr(hitl, "interrupt", responder_revision)
    estado = {
        "tareas_despacho": [
            {"ruta": "aprobar", "estado": "pendiente"},
        ],
    }

    cambios = hitl.revisar_tareas_humanas(estado)

    assert cambios == {"decision_humana": decision}

def test_revisar_aprobaciones_multiples_registra_una_decision_por_tarea(
    monkeypatch,
):
    decisiones = [
        {"posicion": 0, "decision": "aprobar"},
        {"posicion": 1, "decision": "rechazar"},
    ]

    propuesta_primera = {
        "accion": "issue_refund",
        "datos": {"order_id": "pedido-1"},
    }
    propuesta_segunda = {
        "accion": "issue_refund",
        "datos": {"order_id": "pedido-2"},
    }

    def responder_revision(datos_para_revision):
        tareas = datos_para_revision["tareas_humanas"]
        assert [tarea["posicion"] for tarea in tareas] == [0, 1]
        assert [tarea["propuesta"] for tarea in tareas] == [
            propuesta_primera,
            propuesta_segunda,
        ]
        return {"decisiones": decisiones}

    monkeypatch.setattr(hitl, "interrupt", responder_revision)
    estado = {
        "tareas_despacho": [
            {"ruta": "registrar", "estado": "pendiente"},
            {
                "ruta": "aprobar",
                "estado": "pendiente",
                "propuesta": propuesta_primera,
            },
            {
                "ruta": "aprobar",
                "estado": "pendiente",
                "propuesta": propuesta_segunda,
            },
        ],
    }

    cambios = hitl.revisar_tareas_humanas(estado)

    assert cambios == {"decisiones_humanas": decisiones}

@pytest.mark.parametrize(
    ("decisiones", "mensaje"),
    [
        (
            [{"posicion": 0, "decision": "aprobar"}],
            "Se requiere una decisión por cada tarea humana",
        ),
        (
            [
                {"posicion": 0, "decision": "aprobar"},
                {"posicion": 0, "decision": "rechazar"},
            ],
            "La posición de la tarea es inválida o está repetida",
        ),
        (
            [
                {"posicion": 0, "decision": "aprobar"},
                {"posicion": 1, "decision": "confirmar_escalamiento"},
            ],
            "La decisión no corresponde a la ruta de la tarea",
        ),
    ],
    ids=["falta-una-decision", "posicion-repetida", "decision-incompatible"],
)
def test_validar_respuesta_humana_rechaza_decisiones_invalidas(
    decisiones, mensaje
):
    tareas_humanas = [
        {"ruta": "aprobar", "estado": "pendiente"},
        {"ruta": "aprobar", "estado": "pendiente"},
    ]

    with pytest.raises(ValueError, match=mensaje):
        hitl.validar_respuesta_humana({"decisiones": decisiones}, tareas_humanas)