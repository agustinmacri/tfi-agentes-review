import pytest
import src.agente.hitl as hitl


from src.agente.hitl import obtener_tareas_humanas
from src.politicas.resultado import Resultado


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
        return {"decisiones": [{"posicion": 0, "decision": decision}]}

    monkeypatch.setattr(hitl, "interrupt", responder_revision)
    estado = {
        "tareas_despacho": [
            {"ruta": "aprobar", "estado": "pendiente"},
        ],
    }

    cambios = hitl.revisar_tareas_humanas(estado)

    estado_esperado = {"aprobar": "aprobada", "rechazar": "rechazada"}[decision]
    assert cambios == {
        "decisiones_humanas": [{"posicion": 0, "decision": decision}],
        "tareas_despacho": [{"ruta": "aprobar", "estado": estado_esperado}],
    }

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

    assert cambios["decisiones_humanas"] == decisiones
    assert [tarea["estado"] for tarea in cambios["tareas_despacho"]] == [
        "pendiente",
        "aprobada",
        "rechazada",
    ]
    assert estado["tareas_despacho"][1]["estado"] == "pendiente"


def _capturar_hoja(monkeypatch, estado):
    """Ejecuta la revisión y devuelve lo que vio la persona."""
    vistas = []

    def responder_revision(datos_para_revision):
        vistas.append(datos_para_revision)
        decision_por_ruta = {"aprobar": "aprobar", "escalar": "confirmar_escalamiento"}
        decisiones = [
            {"posicion": tarea["posicion"], "decision": decision_por_ruta[tarea["ruta"]]}
            for tarea in datos_para_revision["tareas_humanas"]
        ]
        return {"decisiones": decisiones}

    monkeypatch.setattr(hitl, "interrupt", responder_revision)
    hitl.revisar_tareas_humanas(estado)
    return vistas[0]["tareas_humanas"]


def test_hoja_de_aprobacion_muestra_politica_y_monto(monkeypatch):
    propuesta = {"accion": "issue_refund", "datos": {"tipo_reembolso": "total"}}
    resultado = Resultado(
        decision="requiere_aprobacion",
        ruta="aprobar",
        politica_id="POL-01.TOPE",
        motivo="Reembolso dentro del tope; requiere aprobación.",
        monto_calculado=82.77,
    )
    estado = {"tareas_despacho": [{
        "indice": 0, "ruta": "aprobar", "estado": "pendiente",
        "propuesta": propuesta, "resultado": resultado,
    }]}

    hoja = _capturar_hoja(monkeypatch, estado)

    assert hoja == [{
        "posicion": 0,
        "ruta": "aprobar",
        "decisiones_posibles": ["aprobar", "rechazar", "modificar"],
        "propuesta": propuesta,
        "campos_modificables": ["tipo_reembolso", "item_ids"],
        "politica_id": "POL-01.TOPE",
        "motivo": "Reembolso dentro del tope; requiere aprobación.",
        "monto_calculado": 82.77,
    }]


def test_hoja_de_escalamiento_del_caso_muestra_historial(monkeypatch):
    rechazos = [
        {"intento": 1, "accion": "issue_refund", "politica_id": "POL-01.T1", "motivo": "Atraso menor a 7 días."},
        {"intento": 2, "accion": "issue_refund", "politica_id": "POL-01.T1", "motivo": "Atraso menor a 7 días."},
    ]
    propuestas = [{"accion": "issue_refund", "datos": {"tipo_reembolso": "total"}}]
    estado = {"tareas_despacho": [{
        "ruta": "escalar", "estado": "pendiente", "motivo": "reintentos_agotados",
        "rechazos_previos": rechazos, "propuestas": propuestas, "resultados": [],
    }]}

    hoja = _capturar_hoja(monkeypatch, estado)

    assert hoja == [{
        "posicion": 0,
        "ruta": "escalar",
        "decisiones_posibles": ["confirmar_escalamiento"],
        "motivo_escalamiento": "reintentos_agotados",
        "rechazos_previos": rechazos,
        "propuestas": propuestas,
    }]


def test_hoja_de_escalamiento_por_propuesta_muestra_politica(monkeypatch):
    propuesta = {"accion": "escalate_to_human", "datos": {"motivo": "contradiccion_datos"}}
    resultado = Resultado(
        decision="permitida",
        ruta="escalar",
        politica_id="POL-05",
        motivo="Escalamiento a una persona.",
    )
    estado = {"tareas_despacho": [{
        "indice": 0, "ruta": "escalar", "estado": "pendiente",
        "propuesta": propuesta, "resultado": resultado,
    }]}

    hoja = _capturar_hoja(monkeypatch, estado)

    assert hoja[0]["propuesta"] == propuesta
    assert hoja[0]["politica_id"] == "POL-05"
    assert "rechazos_previos" not in hoja[0]


@pytest.mark.parametrize(
    ("respuesta", "mensaje"),
    [
        (
            {"decisiones": [{"posicion": 0, "decision": "aprobar"}]},
            "Se requiere una decisión por cada tarea humana",
        ),
        (
            {"decisiones": [
                {"posicion": 0, "decision": "aprobar"},
                {"posicion": 0, "decision": "rechazar"},
            ]},
            "La posición de la tarea es inválida o está repetida",
        ),
        (
            {"decisiones": [
                {"posicion": 0, "decision": "aprobar"},
                {"posicion": 1, "decision": "confirmar_escalamiento"},
            ]},
            "La decisión no corresponde a la ruta de la tarea",
        ),
        (
            {"decision": "aprobar"},
            "Se requiere una decisión por cada tarea humana",
        ),
    ],
    ids=["falta-una-decision", "posicion-repetida", "decision-incompatible", "formato-sin-lista"],
)
def test_validar_respuesta_humana_rechaza_decisiones_invalidas(
    respuesta, mensaje
):
    tareas_humanas = [
        {"ruta": "aprobar", "estado": "pendiente"},
        {"ruta": "aprobar", "estado": "pendiente"},
    ]

    with pytest.raises(ValueError, match=mensaje):
        hitl.validar_respuesta_humana(respuesta, tareas_humanas)
