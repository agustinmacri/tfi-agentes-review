# Reglas de la política de reclamos (versión 0.2).
# Cada función responde una sola pregunta sobre los datos del caso.

from datetime import datetime


# --- Definiciones operativas (sección 3.1 del documento) ---

def esta_entregado(pedido: dict) -> bool:
    # Entregado = tiene fecha de entrega.
    # El contexto ya oculta las fechas posteriores a la reseña, así que esto es "entregado a as_of".
    return pedido["delivered_date"] is not None


def esta_anulado(pedido: dict) -> bool:
    return pedido["order_status"] in ("canceled", "unavailable")


def esta_vencido(pedido: dict, as_of: datetime) -> bool:
    # Vencido = no se entregó, no se anuló y la fecha estimada ya pasó.
    # Un pedido anulado no llegó porque se canceló: no es un atraso.
    if esta_entregado(pedido) or esta_anulado(pedido):
        return False
    return pedido["estimated_delivery_date"] < as_of


def dias_de_atraso(pedido: dict, as_of: datetime) -> int:
    # Solo cuenta para pedidos vencidos; en cualquier otro caso es 0.
    if not esta_vencido(pedido, as_of):
        return 0
    return (as_of.date() - pedido["estimated_delivery_date"].date()).days


def pago_verificable(pedido: dict) -> bool:
    # Hay pago registrado y es mayor que cero.
    total = pedido["payments"]["total"]
    return total is not None and total > 0


def buscar_pedido(contexto: dict, order_id: str) -> dict | None:
    # Devuelve el pedido del contexto con ese order_id, o None si no está.
    for pedido in contexto["orders"]:
        if pedido["order_id"] == order_id:
            return pedido
    return None