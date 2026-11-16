from datetime import datetime

from src.politicas.reglas import (
    esta_entregado,
    esta_anulado,
    esta_vencido,
    dias_de_atraso,
    pago_verificable,
)


# Un pedido inventado, con la misma forma que los pedidos de get_case_context().
def pedido_de_prueba(**cambios) -> dict:
    pedido = {
        "order_status": "shipped",
        "estimated_delivery_date": datetime(2018, 3, 10),
        "delivered_date": None,
        "payments": {"total": 180.0, "payments": []},
    }
    pedido.update(cambios)
    return pedido


# La fecha de la reseña que usamos en todas las pruebas.
AS_OF = datetime(2018, 3, 20)


def test_pedido_sin_fecha_de_entrega_no_esta_entregado():
    assert esta_entregado(pedido_de_prueba()) is False


def test_pedido_con_fecha_de_entrega_esta_entregado():
    pedido = pedido_de_prueba(delivered_date=datetime(2018, 3, 8))
    assert esta_entregado(pedido) is True


def test_pedido_cancelado_esta_anulado():
    assert esta_anulado(pedido_de_prueba(order_status="canceled")) is True


def test_pedido_en_camino_con_fecha_pasada_esta_vencido():
    assert esta_vencido(pedido_de_prueba(), AS_OF) is True


def test_pedido_anulado_no_cuenta_como_vencido():
    assert esta_vencido(pedido_de_prueba(order_status="canceled"), AS_OF) is False


def test_dias_de_atraso():
    # Fecha estimada el 10/03, reseña el 20/03: 10 días.
    assert dias_de_atraso(pedido_de_prueba(), AS_OF) == 10


def test_pedido_entregado_no_tiene_atraso():
    pedido = pedido_de_prueba(delivered_date=datetime(2018, 3, 15))
    assert dias_de_atraso(pedido, AS_OF) == 0


def test_pago_desconocido_no_es_verificable():
    pedido = pedido_de_prueba(payments={"total": None, "payments": []})
    assert pago_verificable(pedido) is False