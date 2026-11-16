from datetime import datetime

from src.politicas.reembolso import evaluar_reembolso
from src.tools.acciones import IssueRefund


# --- Datos de prueba ---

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


def reembolso(tipo: str, reclamo: str, items=None, pedido="pedido1") -> IssueRefund:
    return IssueRefund(order_id=pedido, tipo_reembolso=tipo, item_ids=items or [],
                       tipo_reclamo=reclamo, justificacion="Justificación de prueba del reembolso.")


# --- Reembolso total ---

def test_total_con_atraso_suficiente_requiere_aprobacion():
    resultado = evaluar_reembolso(reembolso("total", "no_recibido"), contexto_de_prueba())
    assert resultado.decision == "requiere_aprobacion"
    assert resultado.monto_calculado == 180.0


def test_total_con_poco_atraso_se_rechaza():
    contexto = contexto_de_prueba(estimated_delivery_date=datetime(2018, 3, 17))  # 3 días
    resultado = evaluar_reembolso(reembolso("total", "no_recibido"), contexto)
    assert resultado.decision == "rechazada"
    assert resultado.ruta == "rechazar"
    assert resultado.politica_id == "POL-01.T1"


def test_no_recibido_pero_entregado_se_escala():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO)
    resultado = evaluar_reembolso(reembolso("total", "no_recibido"), contexto)
    assert resultado.decision == "rechazada"
    assert resultado.politica_id == "POL-01.T3"
    assert resultado.ruta == "escalar"


def test_pedido_cancelado_se_reembolsa():
    contexto = contexto_de_prueba(order_status="canceled")
    resultado = evaluar_reembolso(reembolso("total", "no_recibido"), contexto)
    assert resultado.decision == "requiere_aprobacion"


def test_sin_pago_es_informacion_insuficiente():
    contexto = contexto_de_prueba(payments={"total": None, "payments": []})
    resultado = evaluar_reembolso(reembolso("total", "no_recibido"), contexto)
    assert resultado.decision == "informacion_insuficiente"


def test_monto_sobre_el_tope_se_escala():
    contexto = contexto_de_prueba(payments={"total": 1500.0, "payments": []})
    resultado = evaluar_reembolso(reembolso("total", "no_recibido"), contexto)
    assert resultado.ruta == "escalar"
    assert resultado.politica_id == "POL-01.TOPE"


def test_pedido_que_no_es_del_caso_se_rechaza():
    resultado = evaluar_reembolso(reembolso("total", "no_recibido", pedido="otro"), contexto_de_prueba())
    assert resultado.politica_id == "G-01"
    assert resultado.ruta == "rechazar"


def test_total_con_items_se_rechaza():
    resultado = evaluar_reembolso(reembolso("total", "no_recibido", items=[1]), contexto_de_prueba())
    assert resultado.ruta == "rechazar"
    assert resultado.politica_id == "POL-01.T4"


# --- Reembolso parcial ---

def test_parcial_por_item_faltante_reembolsa_solo_el_precio():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO)
    resultado = evaluar_reembolso(reembolso("parcial", "faltan_items", items=[2]), contexto)
    assert resultado.decision == "requiere_aprobacion"
    assert resultado.monto_calculado == 50.0  # sin flete


def test_faltan_items_en_pedido_de_un_item_se_escala():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO, items=[item(1, 100.0)])
    resultado = evaluar_reembolso(reembolso("parcial", "faltan_items", items=[1]), contexto)
    assert resultado.ruta == "escalar"
    assert resultado.politica_id == "POL-01.P4"


def test_parcial_con_item_inexistente_se_rechaza():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO)
    resultado = evaluar_reembolso(reembolso("parcial", "danado", items=[9]), contexto)
    assert resultado.politica_id == "G-01"
    assert resultado.ruta == "rechazar"


def test_parcial_de_pedido_no_entregado_se_escala():
    resultado = evaluar_reembolso(reembolso("parcial", "danado", items=[1]), contexto_de_prueba())
    assert resultado.ruta == "escalar"
    assert resultado.politica_id == "POL-01.P2"


def test_parcial_sin_pago_es_informacion_insuficiente():
    contexto = contexto_de_prueba(delivered_date=ENTREGADO,
                                  payments={"total": None, "payments": []})
    resultado = evaluar_reembolso(reembolso("parcial", "faltan_items", items=[1]), contexto)
    assert resultado.decision == "informacion_insuficiente"
    assert resultado.politica_id == "POL-01.P5"