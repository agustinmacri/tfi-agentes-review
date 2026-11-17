from datetime import datetime

from src.politicas.validador import validar_accion, validar_caso
import pytest
from src.tools.acciones import ACCIONES, AccionBase


# --- Datos de prueba ---

def item(numero: int, precio: float) -> dict:
    return {"order_item_id": numero, "price": precio, "freight_value": 15.0, "seller_id": "vendedor1"}


def contexto_de_prueba(orders_missing=False) -> dict:
    # Un pedido de 2 ítems entregado el 08/03; la reseña es del 20/03.
    pedido = {
        "order_id": "pedido1",
        "order_status": "delivered",
        "estimated_delivery_date": datetime(2018, 3, 10),
        "delivered_date": datetime(2018, 3, 8),
        "items": [item(1, 100.0), item(2, 50.0)],
        "items_missing": False,
        "payments": {"total": 180.0, "payments": []},
    }
    return {"as_of": datetime(2018, 3, 20), "orders_missing": orders_missing,
            "review": {"message": "Veio só 1 de 2 itens."},
            "orders": [] if orders_missing else [pedido], "sellers": []}


JUSTIFICACION = "Justificación de prueba de la acción."

REEMBOLSO_ITEM_2 = {"order_id": "pedido1", "tipo_reembolso": "parcial", "item_ids": [2],
                    "tipo_reclamo": "faltan_items", "justificacion": JUSTIFICACION}


# --- Una acción ---

def test_accion_inexistente_se_rechaza():
    resultado = validar_accion("dar_cupon", {}, contexto_de_prueba())
    assert resultado.politica_id == "VAL-01"
    assert resultado.ruta == "rechazar"


def test_ficha_mal_completada_se_rechaza_explicando_el_error():
    datos = {**REEMBOLSO_ITEM_2, "tipo_reembolso": "medio"}
    resultado = validar_accion("issue_refund", datos, contexto_de_prueba())
    assert resultado.politica_id == "VAL-02"
    assert "tipo_reembolso" in resultado.motivo
    assert resultado.ruta == "rechazar"


def test_sin_pedidos_no_se_puede_reembolsar():
    resultado = validar_accion("issue_refund", REEMBOLSO_ITEM_2, contexto_de_prueba(orders_missing=True))
    assert resultado.politica_id == "G-02"


def test_reembolso_valido_llega_a_su_politica():
    resultado = validar_accion("issue_refund", REEMBOLSO_ITEM_2, contexto_de_prueba())
    assert resultado.decision == "requiere_aprobacion"
    assert resultado.monto_calculado == 50.0


# --- Un caso con varias acciones ---

def test_no_se_reembolsa_y_reenvia_el_mismo_item():
    reenvio = {"order_id": "pedido1", "item_ids": [2], "tipo_reclamo": "faltan_items",
               "justificacion": JUSTIFICACION}
    resultados = validar_caso([
        {"accion": "issue_refund", "datos": REEMBOLSO_ITEM_2},
        {"accion": "reship_items", "datos": reenvio},
    ], contexto_de_prueba())
    assert resultados[0].decision == "requiere_aprobacion"
    assert resultados[1].politica_id == "POL-02.R3"


def test_respuesta_puede_mencionar_el_reembolso_propuesto_en_el_caso():
    respuesta = {"texto_respuesta": "Seu estorno está em análise.", "tipo_reclamo": "faltan_items",
                 "justificacion": JUSTIFICACION}
    resultados = validar_caso([
        {"accion": "issue_refund", "datos": REEMBOLSO_ITEM_2},
        {"accion": "draft_customer_reply", "datos": respuesta},
    ], contexto_de_prueba())
    assert resultados[1].decision == "permitida"


def test_accion_sin_politica_falla(monkeypatch):
    monkeypatch.setitem(ACCIONES, "send_coupon", AccionBase)
    datos = {"tipo_reclamo": "otro", "justificacion": JUSTIFICACION}
    with pytest.raises(ValueError, match="sin política"):
        validar_accion("send_coupon", datos, contexto_de_prueba())


def test_reembolso_pendiente_de_informacion_bloquea_el_reenvio():
    # Sin pago, el reembolso va a una persona; si lo aprueba, el reenvío sería un pago doble.
    contexto = contexto_de_prueba()
    contexto["orders"][0]["payments"] = {"total": None, "payments": []}
    item_2 = {"order_id": "pedido1", "item_ids": [2], "tipo_reclamo": "danado",
              "justificacion": JUSTIFICACION}
    resultados = validar_caso([
        {"accion": "issue_refund", "datos": {**item_2, "tipo_reembolso": "parcial"}},
        {"accion": "reship_items", "datos": item_2},
    ], contexto)
    assert resultados[0].politica_id == "POL-01.P5"
    assert resultados[1].politica_id == "POL-02.R3"
    assert resultados[1].ruta == "rechazar"