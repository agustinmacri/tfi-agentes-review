import pytest
from pydantic import ValidationError

from src.tools.acciones import ACCIONES, IssueRefund, ReshipItems, DraftCustomerReply


# Campos comunes que completan todas las acciones.
COMUNES = {
    "tipo_reclamo": "no_recibido",
    "justificacion": "Pedido vencido hace 10 días y sin fecha de entrega.",
}


def test_hay_seis_acciones():
    assert len(ACCIONES) == 6


def test_reembolso_total_valido():
    accion = IssueRefund(order_id="abc123", tipo_reembolso="total", **COMUNES)
    assert accion.item_ids == []


def test_reembolso_con_tipo_inexistente_falla():
    with pytest.raises(ValidationError):
        IssueRefund(order_id="abc123", tipo_reembolso="medio", **COMUNES)


def test_reembolso_sin_justificacion_falla():
    datos = {**COMUNES, "justificacion": "porque sí"}
    with pytest.raises(ValidationError):
        IssueRefund(order_id="abc123", tipo_reembolso="total", **datos)


def test_reenvio_sin_items_falla():
    with pytest.raises(ValidationError):
        ReshipItems(order_id="abc123", item_ids=[], **COMUNES)


def test_respuesta_demasiado_larga_falla():
    with pytest.raises(ValidationError):
        DraftCustomerReply(texto_respuesta="a" * 1001, **COMUNES)

def test_reembolso_con_campo_inventado_falla():
    with pytest.raises(ValidationError):
        IssueRefund(order_id="abc123", tipo_reembolso="total", monto=500, **COMUNES)