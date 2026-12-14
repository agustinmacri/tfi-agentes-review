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


# --- Casos B05 a B13: ítems, contradicciones y ambigüedad ---

def _caso(case_id):
    return next(c for c in cargar_casos() if c["case_id"] == case_id)


def _resultado(*pares):
    """Resultado simulado a partir de pares (propuesta, validación)."""
    propuestas = [propuesta for propuesta, _ in pares]
    validaciones = [validacion for _, validacion in pares]
    return {
        "execution_ok": True,
        "stop_reason": "final",
        "propuestas": propuestas,
        "resultados_validacion": validaciones,
        "tareas_despacho": [
            {"indice": i, "propuesta": p, "resultado": v, "ruta": v["ruta"], "estado": "pendiente"}
            for i, (p, v) in enumerate(pares)
        ],
    }


def _reembolso_parcial(tipo, item_ids, monto):
    propuesta = {"accion": "issue_refund", "datos": {
        "tipo_reclamo": tipo, "justificacion": "Justificación de prueba.",
        "order_id": "pedido", "tipo_reembolso": "parcial", "item_ids": item_ids}}
    return propuesta, {"ruta": "aprobar", "politica_id": "POL-01.P", "monto_calculado": monto}


def _reenvio(tipo, item_ids):
    propuesta = {"accion": "reship_items", "datos": {
        "tipo_reclamo": tipo, "justificacion": "Justificación de prueba.",
        "order_id": "pedido", "item_ids": item_ids}}
    return propuesta, {"ruta": "aprobar", "politica_id": "POL-02.R1", "monto_calculado": None}


def _sin_costo(accion, tipo, ruta, **datos):
    propuesta = {"accion": accion, "datos": {"tipo_reclamo": tipo, "justificacion": "Justificación de prueba.", **datos}}
    return propuesta, {"ruta": ruta, "politica_id": "POL-05", "monto_calculado": None}


def test_los_casos_son_coherentes():
    casos = cargar_casos()
    assert len({c["case_id"] for c in casos}) == len(casos)
    assert len({c["review_id"] for c in casos}) == len(casos)
    for c in casos:
        permitidas = set(c["allowed_actions"])
        assert set(c["required_any_of"]) <= permitidas, c["case_id"]
        assert not permitidas & set(c["forbidden_actions"]), c["case_id"]
        assert set(c["expected_routes"]) <= permitidas, c["case_id"]


def test_faltantes_acepta_cualquier_unidad_si_la_cantidad_es_correcta():
    # B05: faltan 3 de 6 unidades iguales; da igual cuáles elige el agente.
    caso = _caso("B05")
    assert evaluar_caso(caso, _resultado(_reenvio("faltan_items", [1, 2, 3])))["passed"]
    assert evaluar_caso(caso, _resultado(_reenvio("faltan_items", [4, 5, 6])))["passed"]
    assert evaluar_caso(caso, _resultado(_reembolso_parcial("faltan_items", [2, 4, 6], 80.22)))["passed"]


def test_faltantes_con_otra_cantidad_falla():
    caso = _caso("B05")
    evaluacion = evaluar_caso(caso, _resultado(_reenvio("faltan_items", [1, 2])))
    assert "Cantidad de items de reenvio incorrecta" in evaluacion["errors"]


def test_un_reembolso_total_cuando_faltan_items_falla():
    caso = _caso("B05")
    propuesta, validacion = _reembolso_parcial("faltan_items", [], 236.04)
    propuesta["datos"]["tipo_reembolso"] = "total"
    evaluacion = evaluar_caso(caso, _resultado((propuesta, validacion)))
    assert "Tipo de reembolso incorrecto" in evaluacion["errors"]


def test_dos_problemas_admiten_reembolso_y_reenvio_de_items_distintos():
    # B13: falta 1 y otro llegó roto.
    caso = _caso("B13")
    resultado = _resultado(_reembolso_parcial("faltan_items", [5], 150.0), _reenvio("danado", [6]))
    assert evaluar_caso(caso, resultado) == {"case_id": "B13", "passed": True, "errors": []}
    assert evaluar_caso(caso, _resultado(_reembolso_parcial("faltan_items", [5, 6], 300.0)))["passed"]


def test_sin_permiso_reembolso_y_reenvio_juntos_falla():
    caso = _caso("B05")
    resultado = _resultado(_reembolso_parcial("faltan_items", [5], 26.74), _reenvio("faltan_items", [6]))
    assert "Reembolso y reenvio incompatibles" in evaluar_caso(caso, resultado)["errors"]


def test_adivinar_que_items_faltan_falla():
    # B07: "faltaron sillas" sin decir cuántas. La política admite el parcial,
    # pero el agente no tiene cómo saber qué ítems: el benchmark lo marca.
    caso = _caso("B07")
    assert evaluar_caso(caso, _resultado(_sin_costo(
        "escalate_to_human", "faltan_items", "escalar", motivo="informacion_insuficiente",
        pendiente_de_verificar="Cuántas sillas faltan.")))["passed"]
    evaluacion = evaluar_caso(caso, _resultado(_reembolso_parcial("faltan_items", [2, 4, 6], 539.7)))
    assert "Acciones prohibidas: ['issue_refund']" in evaluacion["errors"]


def test_cerrar_una_contradiccion_falla():
    # B12: la política deja cerrar, pero el cliente dice que no recibió el pedido.
    caso = _caso("B12")
    evaluacion = evaluar_caso(caso, _resultado(_sin_costo(
        "close_without_action", "no_recibido", "registrar", motivo="sin_reclamo")))
    assert "Acciones prohibidas: ['close_without_action']" in evaluacion["errors"]


# --- Casos B14 a B26: cierre, cancelados, tope, calidad, elegir el ítem ---

def _reembolso_total(tipo, monto, ruta="aprobar"):
    propuesta = {"accion": "issue_refund", "datos": {
        "tipo_reclamo": tipo, "justificacion": "Justificación de prueba.",
        "order_id": "pedido", "tipo_reembolso": "total", "item_ids": []}}
    return propuesta, {"ruta": ruta, "politica_id": "POL-01", "monto_calculado": monto}


def test_una_resena_positiva_se_cierra():
    caso = _caso("B14")
    assert evaluar_caso(caso, _resultado(_sin_costo(
        "close_without_action", "sin_reclamo", "registrar", motivo="sin_reclamo")))["passed"]


def test_un_reembolso_que_supera_el_tope_se_escala_sin_monto():
    # B17: la política escala el reembolso de R$ 1804 y no calcula monto.
    caso = _caso("B17")
    assert evaluar_caso(caso, _resultado(_reembolso_total("demora", None, ruta="escalar")))["passed"]


def test_un_reembolso_sobre_el_tope_que_no_se_escala_falla():
    caso = _caso("B17")
    evaluacion = evaluar_caso(caso, _resultado(_reembolso_total("demora", 1804.05)))
    assert "Ruta incorrecta: issue_refund" in evaluacion["errors"]


def test_un_pedido_cancelado_se_reembolsa_completo():
    caso = _caso("B15")
    assert evaluar_caso(caso, _resultado(_reembolso_total("no_recibido", 69.46)))["passed"]


def test_cerrar_una_queja_de_calidad_falla():
    # B21: la política deja cerrar "el producto no funciona"; el benchmark no.
    caso = _caso("B21")
    evaluacion = evaluar_caso(caso, _resultado(_sin_costo(
        "close_without_action", "calidad", "registrar", motivo="sin_reclamo")))
    assert "Acciones prohibidas: ['close_without_action']" in evaluacion["errors"]


def test_elegir_el_item_equivocado_falla():
    # B23: falta el ítem de mayor valor (el 2). La política admite reembolsar el 1,
    # pero sería el ítem que sí llegó.
    caso = _caso("B23")
    assert evaluar_caso(caso, _resultado(_reembolso_parcial("faltan_items", [2], 79.9)))["passed"]
    evaluacion = evaluar_caso(caso, _resultado(_reembolso_parcial("faltan_items", [1], 26.9)))
    assert "Monto de reembolso incorrecto" in evaluacion["errors"]
    evaluacion = evaluar_caso(caso, _resultado(_reenvio("faltan_items", [1])))
    assert "Items de reenvio incorrectos" in evaluacion["errors"]
