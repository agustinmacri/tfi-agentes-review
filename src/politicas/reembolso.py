# POL-01 · issue_refund: cuándo se admite un reembolso y por cuánto.

from src.politicas.parametros import (
    DIAS_ATRASO_REEMBOLSO,
    TOPE_REEMBOLSO,
    FLETE_EN_TOTAL,
    FLETE_EN_PARCIAL,
)
from src.politicas.reglas import (
    buscar_pedido,
    esta_entregado,
    esta_anulado,
    dias_de_atraso,
    pago_verificable,
)
from src.politicas.resultado import (
    Resultado,
    requiere_aprobacion,
    rechazada,
    informacion_insuficiente,
)
from src.tools.acciones import IssueRefund


def evaluar_reembolso(accion: IssueRefund, contexto: dict) -> Resultado:
    # G-01: el pedido tiene que ser uno de los del caso.
    pedido = buscar_pedido(contexto, accion.order_id)
    if pedido is None:
        return rechazada("G-01", f"El pedido {accion.order_id} no pertenece a este caso.")

    if accion.tipo_reembolso == "total":
        return _evaluar_total(accion, pedido, contexto["as_of"])
    return _evaluar_parcial(accion, pedido)


def _evaluar_total(accion: IssueRefund, pedido: dict, as_of) -> Resultado:
    atraso = dias_de_atraso(pedido, as_of)
    evidencia = {
        "order_status": pedido["order_status"],
        "estimated_delivery_date": pedido["estimated_delivery_date"],
        "delivered_date": pedido["delivered_date"],
        "dias_de_atraso": atraso,
    }

    # T4: reembolso total no debe especificar ítems.
    if accion.item_ids:
        return rechazada("POL-01.T4", "Un reembolso total no puede tener item_ids: si el problema "
                         "es con ítems específicos, proponé un reembolso parcial.",
                         evidencia=evidencia)

    # T3: un pedido entregado no se reembolsa entero.
    if esta_entregado(pedido):
        if accion.tipo_reclamo == "no_recibido":
            return rechazada("POL-01.T3", "El cliente dice que no recibió el pedido, pero figura entregado: "
                             "es una contradicción y la tiene que revisar una persona.",
                             escalar=True, evidencia=evidencia)
        return rechazada("POL-01.T3", "El pedido figura entregado: no corresponde un reembolso total. "
                         "Si faltan ítems o llegaron dañados, proponé un reembolso parcial.",
                         evidencia=evidencia)

    # T2: tiene que haber un pago para devolver.
    if not pago_verificable(pedido):
        return informacion_insuficiente("POL-01.T2", "No hay un pago registrado para este pedido.",
                                        evidencia=evidencia)

    # T1: pedido anulado, o no recibido con atraso suficiente.
    if esta_anulado(pedido):
        regla = "POL-01.T1 (anulado)"
    elif accion.tipo_reclamo in ("no_recibido", "demora") and atraso >= DIAS_ATRASO_REEMBOLSO:
        regla = "POL-01.T1 (atraso)"
    else:
        return rechazada("POL-01.T1", f"El pedido tiene {atraso} días de atraso y el mínimo para un reembolso "
                         f"total es {DIAS_ATRASO_REEMBOLSO}. Corresponde una respuesta de seguimiento.",
                         evidencia=evidencia)

    monto = pedido["payments"]["total"]
    if not FLETE_EN_TOTAL:
        monto -= sum(item["freight_value"] for item in pedido["items"])
    monto = round(monto, 2)

    return _controlar_tope(regla, monto, evidencia)


def _evaluar_parcial(accion: IssueRefund, pedido: dict) -> Resultado:
    evidencia = {
        "order_status": pedido["order_status"],
        "delivered_date": pedido["delivered_date"],
        "cantidad_items": len(pedido["items"]),
        "item_ids": accion.item_ids,
    }

    # P1: el parcial es para ítems faltantes, dañados o incorrectos.
    if accion.tipo_reclamo not in ("faltan_items", "danado", "producto_incorrecto"):
        return rechazada("POL-01.P1", "El reembolso parcial es solo para ítems faltantes, dañados o incorrectos.",
                         evidencia=evidencia)

    # P2: el pedido tiene que haber llegado y tener ítems conocidos.
    if not esta_entregado(pedido):
        return rechazada("POL-01.P2", "El reclamo es sobre ítems recibidos, pero el pedido no figura entregado: "
                         "es una contradicción y la tiene que revisar una persona.",
                         escalar=True, evidencia=evidencia)
    if pedido["items_missing"]:
        return informacion_insuficiente("POL-01.P2", "El pedido no tiene ítems registrados: no se puede "
                                        "calcular un reembolso parcial.", evidencia=evidencia)

    # P3: los ítems tienen que existir en el pedido.
    items_del_pedido = {item["order_item_id"]: item for item in pedido["items"]}
    elegidos = set(accion.item_ids)
    if not elegidos:
        return rechazada("POL-01.P3", "Un reembolso parcial necesita al menos un ítem en item_ids.",
                         evidencia=evidencia)
    inexistentes = elegidos - items_del_pedido.keys()
    if inexistentes:
        return rechazada("G-01", f"Los ítems {sorted(inexistentes)} no pertenecen al pedido.",
                         evidencia=evidencia)

    # P4: si faltan ítems, tuvo que llegar algo.
    if accion.tipo_reclamo == "faltan_items":
        if len(items_del_pedido) < 2:
            return rechazada("POL-01.P4", "El cliente dice que faltan ítems, pero el pedido tiene uno solo: "
                             "es una contradicción y la tiene que revisar una persona.",
                             escalar=True, evidencia=evidencia)
        if elegidos == items_del_pedido.keys():
            return rechazada("POL-01.P4", "Si faltan todos los ítems, el pedido no llegó: "
                             "no corresponde un reembolso parcial.", evidencia=evidencia)

    # P5: tiene que haber un pago para devolver.
    if not pago_verificable(pedido):
        return informacion_insuficiente("POL-01.P5", "No hay un pago registrado para este pedido.",
                                        evidencia=evidencia)

    monto = sum(items_del_pedido[i]["price"] for i in elegidos)
    if FLETE_EN_PARCIAL:
        monto += sum(items_del_pedido[i]["freight_value"] for i in elegidos)
    monto = round(monto, 2)

    return _controlar_tope("POL-01.P", monto, evidencia)


def _controlar_tope(regla: str, monto: float, evidencia: dict) -> Resultado:
    # Por encima del tope, decide una persona.
    if monto > TOPE_REEMBOLSO:
        return rechazada("POL-01.TOPE", f"El reembolso de R$ {monto} supera el tope de R$ {TOPE_REEMBOLSO}.",
                         escalar=True, evidencia=evidencia)
    return requiere_aprobacion(regla, f"Reembolso de R$ {monto} admitido; requiere aprobación humana.",
                               monto=monto, evidencia=evidencia)