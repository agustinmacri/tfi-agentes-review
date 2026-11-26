import pytest

from benchmark.metrics import evaluar_caso
from benchmark.run_benchmark import cargar_casos


@pytest.fixture
def caso():
    """Caso B03: pedido con 7 dias de atraso."""
    return next(
        c for c in cargar_casos()
        if c["case_id"] == "B03"
    )


@pytest.fixture
def resultado_correcto():
    """Resultado simulado que cumple el Ground Truth."""

    propuesta = {
        "accion": "issue_refund",
        "datos": {
            "tipo_reclamo": "no_recibido",
            "justificacion": (
                "El pedido no fue recibido "
                "y tiene siete dias de atraso."
            ),
            "order_id": "512485d4e17f424aef2b67cb443172ca",
            "tipo_reembolso": "total",
            "item_ids": [],
        },
    }

    validacion = {
        "decision": "requiere_aprobacion",
        "ruta": "aprobar",
        "politica_id": "POL-01.T1 (atraso)",
        "monto_calculado": 116.62,
    }

    return {
        "case_id": "B03",
        "execution_ok": True,
        "stop_reason": "final",
        "intentos": 1,
        "latency_seconds": 1.5,
        "propuestas": [propuesta],
        "resultados_validacion": [validacion],
        "rechazos_previos": [],
        "tareas_despacho": [
            {
                "indice": 0,
                "propuesta": propuesta,
                "resultado": validacion,
                "ruta": "aprobar",
                "estado": "pendiente",
            }
        ],
    }


def test_resultado_correcto(caso, resultado_correcto):
    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is True
    assert evaluacion["errors"] == []


def test_accion_requerida_ausente(caso, resultado_correcto):
    resultado_correcto["propuestas"] = []
    resultado_correcto["resultados_validacion"] = []
    resultado_correcto["tareas_despacho"] = []

    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is False
    assert "Falta una accion requerida" in evaluacion["errors"]


def test_accion_prohibida(caso, resultado_correcto):
    resultado_correcto["propuestas"][0]["accion"] = (
        "close_without_action"
    )

    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is False
    assert any(
        "Acciones prohibidas" in error
        for error in evaluacion["errors"]
    )


def test_ruta_incorrecta(caso, resultado_correcto):
    resultado_correcto["resultados_validacion"][0]["ruta"] = (
        "registrar"
    )

    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is False
    assert "Ruta incorrecta: issue_refund" in evaluacion["errors"]


def test_monto_incorrecto(caso, resultado_correcto):
    resultado_correcto["resultados_validacion"][0][
        "monto_calculado"
    ] = 500.0

    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is False
    assert "Monto de reembolso incorrecto" in evaluacion["errors"]


def test_tipo_reclamo_incorrecto(caso, resultado_correcto):
    resultado_correcto["propuestas"][0]["datos"][
        "tipo_reclamo"
    ] = "danado"

    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is False
    assert (
        "Tipo de reclamo incorrecto: issue_refund"
        in evaluacion["errors"]
    )


def test_tarea_faltante(caso, resultado_correcto):
    resultado_correcto["tareas_despacho"] = []

    evaluacion = evaluar_caso(
        caso, resultado_correcto
    )

    assert evaluacion["passed"] is False
    assert "Cantidad de tareas incorrecta" in evaluacion["errors"]


def test_error_de_ejecucion(caso):
    resultado = {
        "case_id": "B03",
        "execution_ok": False,
        "error": "Error simulado de Gemini",
    }

    evaluacion = evaluar_caso(caso, resultado)

    assert evaluacion["passed"] is False
    assert "Error de ejecucion" in evaluacion["errors"]
