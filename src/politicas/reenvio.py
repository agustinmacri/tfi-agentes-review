# POL-02 · reship_items: cuándo se admite un reenvío y cuánto cuesta.

from src.politicas.parametros import DIAS_ATRASO_REEMBOLSO, TOPE_REEMBOLSO
from src.politicas.reglas import (
    buscar_pedido,
    esta_entregado,
    esta_anulado,
    dias_de_atraso,
)
from src.politicas.resultado import (
    Resultado,
    requiere_aprobacion,
    rechazada,
    informacion_insuficiente,
)
from src.tools.acciones import ReshipItems


def evaluar_reenvio(accion: ReshipItems, contexto: dict) -> Resultado:
    # G-01: el pedido tiene que ser uno de los del caso.
    pedido = buscar_pedido(contexto, accion.order_id)
    if pedido is None:
        return rechazada("G-01", f"El pedido {accion.order_id} no pertenece a este caso.")

    atraso = dias_de_atraso(pedido, contexto["as_of"])
    evidencia = {
        "order_status": pedido["order_status"],
        "delivered_date": pedido["delivered_date"],
        "dias_de_atraso": atraso,
        "cantidad_items": len(pedido["items"]),
        "item_ids": accion.item_ids,
    }

    # R4: un pedido anulado no se reenvía, se reembolsa.
    if esta_anulado(pedido):
        return rechazada("POL-02.R4", "El pedido está anulado: no corresponde un reenvío. "
                         "Proponé un reembolso total.", evidencia=evidencia)

    # R2: hay que saber qué ítems tiene el pedido, y los elegidos tienen que existir.
    if pedido["items_missing"]:
        return informacion_insuficiente("POL-02.R2", "El pedido no tiene ítems registrados: "
                                        "no se sabe qué reenviar.", evidencia=evidencia)
    items_del_pedido = {item["order_item_id"]: item for item in pedido["items"]}
    elegidos = set(accion.item_ids)
    inexistentes = elegidos - items_del_pedido.keys()
    if inexistentes:
        return rechazada("G-01", f"Los ítems {sorted(inexistentes)} no pertenecen al pedido.",
                         evidencia=evidencia)

    # R1: el reclamo tiene que justificar el reenvío.
    if accion.tipo_reclamo in ("danado", "producto_incorrecto", "faltan_items"):
        if not esta_entregado(pedido):
            return rechazada("POL-02.R1", "El reclamo es sobre ítems recibidos, pero el pedido no figura "
                             "entregado: es una contradicción y la tiene que revisar una persona.",
                             escalar=True, evidencia=evidencia)
        if accion.tipo_reclamo == "faltan_items":
            if len(items_del_pedido) < 2:
                return rechazada("POL-02.R1", "El cliente dice que faltan ítems, pero el pedido tiene uno solo: "
                                 "es una contradicción y la tiene que revisar una persona.",
                                 escalar=True, evidencia=evidencia)
            if elegidos == items_del_pedido.keys():
                return rechazada("POL-02.R1", "Si faltan todos los ítems, el pedido no llegó: "
                                 "no corresponde reenviar como faltante.", evidencia=evidencia)

    elif accion.tipo_reclamo == "no_recibido":
        # Pedido perdido: vencido con atraso suficiente, y se reenvía completo.
        if esta_entregado(pedido):
            return rechazada("POL-02.R1", "El cliente dice que no recibió el pedido, pero figura entregado: "
                             "es una contradicción y la tiene que revisar una persona.",
                             escalar=True, evidencia=evidencia)
        if atraso < DIAS_ATRASO_REEMBOLSO:
            return rechazada("POL-02.R1", f"El pedido tiene {atraso} días de atraso y el mínimo para "
                             f"considerarlo perdido es {DIAS_ATRASO_REEMBOLSO}. Corresponde una respuesta "
                             "de seguimiento.", evidencia=evidencia)
        if elegidos != items_del_pedido.keys():
            return rechazada("POL-02.R1", "Un pedido perdido se reenvía completo: incluí todos sus ítems.",
                             evidencia=evidencia)

    else:
        return rechazada("POL-02.R1", "El reenvío es solo para ítems dañados, incorrectos, faltantes "
                         "o pedidos perdidos.", evidencia=evidencia)

    # Costo estimado: precio más flete de cada ítem a reenviar.
    costo = round(sum(items_del_pedido[i]["price"] + items_del_pedido[i]["freight_value"]
                      for i in elegidos), 2)
    if costo > TOPE_REEMBOLSO:
        return rechazada("POL-02.TOPE", f"El reenvío cuesta R$ {costo} y supera el tope de R$ {TOPE_REEMBOLSO}.",
                         escalar=True, evidencia=evidencia)

    return requiere_aprobacion("POL-02.R1", f"Reenvío admitido, costo estimado R$ {costo}. Requiere "
                               "aprobación humana y verificación de stock.", monto=costo, evidencia=evidencia)