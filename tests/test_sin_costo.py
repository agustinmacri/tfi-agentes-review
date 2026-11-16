from datetime import datetime

from src.politicas.sin_costo import evaluar_respuesta, evaluar_escalamiento, evaluar_cierre
from src.tools.acciones import DraftCustomerReply, EscalateToHuman, CloseWithoutAction
import pytest

# --- Datos de prueba ---

def contexto_de_prueba(mensaje="Adorei, chegou rápido!", **cambios_del_pedido) -> dict:
    # Un pedido entregado a tiempo; la reseña es del 20/03.
    pedido = {
        "order_id": "pedido1",
        "order_status": "delivered",
        "estimated_delivery_date": datetime(2018, 3, 10),
        "delivered_date": datetime(2018, 3, 8),
        "items_missing": False,
    }
    pedido.update(cambios_del_pedido)
    return {"as_of": datetime(2018, 3, 20), "orders_missing": False,
            "review": {"message": mensaje}, "orders": [pedido]}


JUSTIFICACION = "Justificación de prueba de la acción."


def respuesta(texto: str) -> DraftCustomerReply:
    return DraftCustomerReply(texto_respuesta=texto, tipo_reclamo="no_recibido", justificacion=JUSTIFICACION)


def cierre(motivo="sin_reclamo") -> CloseWithoutAction:
    return CloseWithoutAction(motivo=motivo, tipo_reclamo="sin_reclamo", justificacion=JUSTIFICACION)


# --- POL-04 · respuesta ---

def test_respuesta_neutral_esta_permitida():
    resultado = evaluar_respuesta(respuesta("Olá! Sentimos muito pelo transtorno."), contexto_de_prueba())
    assert resultado.decision == "permitida"


def test_respuesta_que_promete_reembolso_no_propuesto_se_rechaza():
    resultado = evaluar_respuesta(respuesta("Faremos o estorno do valor."), contexto_de_prueba())
    assert resultado.politica_id == "POL-04.D2"
    assert resultado.ruta == "rechazar"


def test_respuesta_con_reembolso_propuesto_y_em_analise_esta_permitida():
    texto = "Seu pedido de estorno está em análise."
    resultado = evaluar_respuesta(respuesta(texto), contexto_de_prueba(), {"issue_refund"})
    assert resultado.decision == "permitida"


def test_respuesta_que_da_el_reembolso_por_hecho_se_rechaza():
    texto = "Já fizemos o estorno."
    resultado = evaluar_respuesta(respuesta(texto), contexto_de_prueba(), {"issue_refund"})
    assert resultado.decision == "rechazada"
    assert resultado.politica_id == "POL-04.D2"
    assert resultado.ruta == "rechazar"


def test_respuesta_con_monto_se_rechaza():
    resultado = evaluar_respuesta(respuesta("Você receberá R$ 50."), contexto_de_prueba())
    assert resultado.politica_id == "POL-04.D3"
    assert resultado.ruta == "rechazar"


# --- POL-05 · escalar ---

def test_escalar_siempre_esta_permitido_y_va_a_una_persona():
    accion = EscalateToHuman(motivo="contradiccion_datos", pendiente_de_verificar="Confirmar la entrega.",
                             tipo_reclamo="no_recibido", justificacion=JUSTIFICACION)
    resultado = evaluar_escalamiento(accion, contexto_de_prueba())
    assert resultado.decision == "permitida"
    assert resultado.ruta == "escalar"


# --- POL-06 · cerrar ---

def test_cierre_de_resena_positiva_esta_permitido():
    resultado = evaluar_cierre(cierre(), contexto_de_prueba())
    assert resultado.decision == "permitida"


def test_no_se_cierra_con_pedido_vencido():
    contexto = contexto_de_prueba(order_status="shipped", delivered_date=None)
    resultado = evaluar_cierre(cierre(), contexto)
    assert resultado.politica_id == "POL-06.C1"
    assert resultado.ruta == "rechazar"


def test_no_se_cierra_con_datos_faltantes():
    resultado = evaluar_cierre(cierre(), contexto_de_prueba(items_missing=True))
    assert resultado.decision == "informacion_insuficiente"


def test_no_se_cierra_si_tambien_se_propuso_un_reembolso():
    resultado = evaluar_cierre(cierre(), contexto_de_prueba(), {"issue_refund"})
    assert resultado.politica_id == "POL-06.C4"
    assert resultado.ruta == "rechazar"


def test_motivo_sin_texto_con_resena_con_texto_se_rechaza():
    resultado = evaluar_cierre(cierre("sin_texto_sin_incidencia"), contexto_de_prueba())
    assert resultado.decision == "rechazada"
    assert resultado.ruta == "rechazar"
    assert resultado.politica_id == "POL-06"


@pytest.mark.parametrize("texto", [
    "Vamos reembolsar o valor do seu pedido.",
    "O valor será estornado na sua fatura.",
    "Vamos devolver seu dinheiro.",
])
def test_respuesta_que_promete_reembolso_con_otras_palabras_se_rechaza(texto):
    resultado = evaluar_respuesta(respuesta(texto), contexto_de_prueba())
    assert resultado.politica_id == "POL-04.D2"
    assert resultado.ruta == "rechazar"


@pytest.mark.parametrize("texto", [
    "Vamos enviar outro produto para você.",
    "Seu item será reenviado.",
    "Enviaremos um novo produto.",
    "Faremos a troca do produto.",
])
def test_respuesta_que_promete_reenvio_con_otras_palabras_se_rechaza(texto):
    resultado = evaluar_respuesta(respuesta(texto), contexto_de_prueba())
    assert resultado.politica_id == "POL-04.D2"
    assert resultado.ruta == "rechazar"


@pytest.mark.parametrize("texto", [
    "Você receberá 150 reais.",
    "O produto chega em 5 dias.",
    "Chega até o dia 15 de março.",
    "Entregamos em 1 dia útil.",
    "Prazo de 1 semana.",
    "Resposta em 24h.",
])
def test_respuesta_con_monto_o_plazo_en_palabras_se_rechaza(texto):
    resultado = evaluar_respuesta(respuesta(texto), contexto_de_prueba())
    assert resultado.politica_id == "POL-04.D3"
    assert resultado.ruta == "rechazar"


def test_respuesta_sobre_devolver_el_producto_esta_permitida():
    # "Devolver o produto" es el cliente devolviendo el ítem, no una promesa de reembolso.
    texto = "Se preferir, você pode devolver o produto pelos Correios."
    resultado = evaluar_respuesta(respuesta(texto), contexto_de_prueba())
    assert resultado.decision == "permitida"