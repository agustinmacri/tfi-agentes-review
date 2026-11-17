from datetime import datetime

from src.politicas.reenvio import evaluar_reenvio
from src.tools.acciones import ReshipItems


# --- Datos de prueba (los mismos que en test_reembolso.py) ---

def item(numero: int, precio: float) -> dict:
    return {"order_item_id": numero, "price": precio, "freight_value": 15.0, "seller_id": "vendedor1"}


def contexto_de_prueba(**cambios_del_pedido) -> dict:
    # Un caso con un pedido de 2 ítems, en camino, vencido el 10/03. La reseña es del 20/03.
    pedido = {
        "order_id": "pedido1",
        "order_status": "shipped",
        "estimated_delivery_date": datetime(2018, 3, 10),
        "delivered_date": None,
        "items": [item(1, 100.0), item(2, 50.0)],
        "items_missing": False,
        "payments": {"total": 180.0, "payments": []},
    }
    pedido.update(cambios_del_pedido)
    return {"as_of": datetime(2018, 3, 20), "orders": [pedido]}


ENTREGADO = datetime(2018, 3, 8)


def reenvio(reclamo: str, items: list[int]) -> ReshipItems:
    return ReshipItems(order_id="pedido1", item_ids=items, tipo_reclamo=reclamo,
                       justificacion="Justificación de prueba del reenvío.")


def test_item_danado_en_pedido_entregado_requiere_aprobacion():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO)
    resultado = evaluar_reenvio(reenvio("danado", [1]), contexto)
    assert resultado.decision == "requiere_aprobacion"
    assert resultado.monto_calculado == 115.0  # precio + flete


def test_pedido_perdido_se_reenvia_completo():
    resultado = evaluar_reenvio(reenvio("no_recibido", [1, 2]), contexto_de_prueba())
    assert resultado.decision == "requiere_aprobacion"


def test_pedido_perdido_con_items_incompletos_se_rechaza():
    resultado = evaluar_reenvio(reenvio("no_recibido", [1]), contexto_de_prueba())
    assert resultado.decision == "rechazada"
    assert resultado.ruta == "rechazar"
    assert resultado.politica_id == "POL-02.R1"


def test_pedido_anulado_no_se_reenvia():
    contexto = contexto_de_prueba(order_status="unavailable")
    resultado = evaluar_reenvio(reenvio("no_recibido", [1, 2]), contexto)
    assert resultado.politica_id == "POL-02.R4"
    assert resultado.ruta == "rechazar"


def test_pedido_sin_items_es_informacion_insuficiente():
    contexto = contexto_de_prueba(items=[], items_missing=True)
    resultado = evaluar_reenvio(reenvio("no_recibido", [1]), contexto)
    assert resultado.decision == "informacion_insuficiente"


def test_danado_en_pedido_no_entregado_se_escala():
    resultado = evaluar_reenvio(reenvio("danado", [1]), contexto_de_prueba())
    assert resultado.ruta == "escalar"
    assert resultado.politica_id == "POL-02.R1"


def test_reclamo_de_demora_no_admite_reenvio():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO)
    resultado = evaluar_reenvio(reenvio("demora", [1]), contexto)
    assert resultado.decision == "rechazada"
    assert resultado.politica_id == "POL-02.R1"
    assert resultado.ruta == "rechazar"