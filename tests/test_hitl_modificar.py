# Tests de la decisión "modificar" en la revisión humana. Usan la política real
# (validar_caso) sobre un pedido de prueba; no necesitan la base ni Gemini.

from datetime import datetime

import pytest

import src.agente.hitl as hitl
from src.agente.nodos import preparar_despacho
from src.politicas.parametros import TOPE_REEMBOLSO
from src.politicas.validador import validar_caso


# --- Datos de prueba ---
# Un pedido entregado con 3 ítems de R$ 700, R$ 400 y R$ 300. El cliente dice que faltaron cosas.

PEDIDO = "pedido1"
JUSTIFICACION = "El cliente informa ítems faltantes y el pedido figura entregado con 3 ítems."


def contexto_de_prueba():
    items = [
        {"order_item_id": 1, "price": 700.0, "freight_value": 15.0, "seller_id": "vendedor1"},
        {"order_item_id": 2, "price": 400.0, "freight_value": 15.0, "seller_id": "vendedor1"},
        {"order_item_id": 3, "price": 300.0, "freight_value": 15.0, "seller_id": "vendedor1"},
    ]
    pedido = {
        "order_id": PEDIDO,
        "order_status": "delivered",
        "estimated_delivery_date": datetime(2018, 3, 10),
        "delivered_date": datetime(2018, 3, 8),
        "items": items,
        "items_missing": False,
        "payments": {"total": 1445.0, "payments": []},
    }
    return {"as_of": datetime(2018, 3, 20), "orders": [pedido], "orders_missing": False, "sellers": []}


def reembolso_parcial(item_ids):
    return {"accion": "issue_refund", "datos": {
        "tipo_reclamo": "faltan_items", "justificacion": JUSTIFICACION,
        "order_id": PEDIDO, "tipo_reembolso": "parcial", "item_ids": item_ids,
    }}


def reenvio(item_ids):
    return {"accion": "reship_items", "datos": {
        "tipo_reclamo": "faltan_items", "justificacion": JUSTIFICACION,
        "order_id": PEDIDO, "item_ids": item_ids,
    }}


def escalamiento():
    return {"accion": "escalate_to_human", "datos": {
        "tipo_reclamo": "faltan_items", "justificacion": JUSTIFICACION,
        "motivo": "contradiccion_datos", "pendiente_de_verificar": "Confirmar qué ítems llegaron.",
    }}


def estado_del_caso(*propuestas):
    """El estado como queda después de validar_politicas y preparar_despacho."""
    estado = {
        "contexto_caso": contexto_de_prueba(),
        "propuestas": list(propuestas),
    }
    estado["resultados_validacion"] = validar_caso(estado["propuestas"], estado["contexto_caso"])
    estado.update(preparar_despacho(estado))
    return estado


def revisar(monkeypatch, estado, *respuestas):
    """Corre la revisión respondiendo en orden; devuelve los cambios y las hojas que vio la persona."""
    hojas = []
    pendientes = list(respuestas)

    def responder(datos_revision):
        hojas.append(datos_revision)
        return pendientes.pop(0)

    monkeypatch.setattr(hitl, "interrupt", responder)
    return hitl.revisar_tareas_humanas(estado), hojas


def modificar(posicion, cambios, comentario="El cliente confirmó por teléfono qué ítem falta."):
    return {"posicion": posicion, "decision": "modificar", "cambios": cambios, "comentario": comentario}


# --- Lo que muestra la hoja ---

def test_la_hoja_ofrece_modificar_y_los_campos_permitidos(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([2, 3]))

    _, hojas = revisar(monkeypatch, estado, {"decisiones": [{"posicion": 0, "decision": "aprobar"}]})

    hoja = hojas[0]["tareas_humanas"][0]
    assert hoja["decisiones_posibles"] == ["aprobar", "rechazar", "modificar"]
    assert hoja["campos_modificables"] == ["tipo_reembolso", "item_ids"]


def test_escalate_to_human_no_se_puede_modificar(monkeypatch):
    estado = estado_del_caso(escalamiento())

    _, hojas = revisar(monkeypatch, estado,
                       {"decisiones": [modificar(0, {"motivo": "otro"})]},
                       {"decisiones": [{"posicion": 0, "decision": "rechazar"}]})

    assert hojas[0]["tareas_humanas"][0]["decisiones_posibles"] == ["rechazar"]
    assert "no corresponde a la ruta" in hojas[1]["error"]


def test_el_caso_completo_escalado_no_se_puede_modificar():
    tarea = {"ruta": "escalar", "estado": "pendiente", "motivo": "reintentos_agotados",
             "rechazos_previos": [], "propuestas": [], "resultados": []}
    assert hitl.decisiones_posibles(tarea) == ["rechazar"]


# --- Modificar una tarea que va a aprobación ---

def test_modificar_un_reembolso_recalcula_el_monto_y_guarda_el_original(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([2, 3]))
    assert estado["tareas_despacho"][0]["resultado"].monto_calculado == 700.0

    cambios, _ = revisar(monkeypatch, estado, {"decisiones": [modificar(0, {"item_ids": [3]})]})

    tarea = cambios["tareas_despacho"][0]
    assert tarea["estado"] == "modificada"
    assert tarea["propuesta"]["datos"]["item_ids"] == [3]
    assert tarea["resultado"].ruta == "aprobar"
    assert tarea["resultado"].monto_calculado == 300.0
    assert tarea["propuesta_original"]["datos"]["item_ids"] == [2, 3]
    assert tarea["resultado_original"].monto_calculado == 700.0
    assert tarea["comentario_humano"] == "El cliente confirmó por teléfono qué ítem falta."
    assert cambios["decisiones_humanas"] == [modificar(0, {"item_ids": [3]})]


def test_modificar_no_altera_el_estado_recibido(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([2, 3]))

    revisar(monkeypatch, estado, {"decisiones": [modificar(0, {"item_ids": [3]})]})

    assert estado["tareas_despacho"][0]["estado"] == "pendiente"
    assert estado["propuestas"][0]["datos"]["item_ids"] == [2, 3]


# --- Modificar una tarea que la política escaló (opción B) ---

def test_un_reembolso_sobre_el_tope_se_puede_corregir_y_queda_aprobable(monkeypatch):
    # Ítems 1 y 2 = R$ 1100: supera el tope y la política lo escala.
    estado = estado_del_caso(reembolso_parcial([1, 2]))
    tarea_antes = estado["tareas_despacho"][0]
    assert tarea_antes["ruta"] == "escalar"
    assert tarea_antes["resultado"].politica_id == "POL-01.TOPE"

    cambios, hojas = revisar(monkeypatch, estado, {"decisiones": [modificar(0, {"item_ids": [2]})]})

    assert hojas[0]["tareas_humanas"][0]["decisiones_posibles"] == ["rechazar", "modificar"]
    tarea = cambios["tareas_despacho"][0]
    assert tarea["estado"] == "modificada"
    assert tarea["resultado"].ruta == "aprobar"
    assert tarea["resultado"].monto_calculado == 400.0 < TOPE_REEMBOLSO


def test_una_modificacion_que_sigue_sobre_el_tope_vuelve_a_preguntar(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([1, 2]))

    cambios, hojas = revisar(monkeypatch, estado,
                             {"decisiones": [modificar(0, {"item_ids": [1, 2]})]},
                             {"decisiones": [modificar(0, {"item_ids": [1]})]})

    assert len(hojas) == 2
    assert "POL-01.TOPE" in hojas[1]["error"]
    assert cambios["tareas_despacho"][0]["resultado"].monto_calculado == 700.0


# --- La política sigue mandando ---

def test_una_modificacion_que_viola_la_politica_vuelve_a_preguntar(monkeypatch):
    # Los 3 ítems: si falta todo, no corresponde un parcial.
    estado = estado_del_caso(reembolso_parcial([2, 3]))

    cambios, hojas = revisar(monkeypatch, estado,
                             {"decisiones": [modificar(0, {"item_ids": [1, 2, 3]})]},
                             {"decisiones": [{"posicion": 0, "decision": "aprobar"}]})

    assert "no cumple la política" in hojas[1]["error"]
    assert cambios["tareas_despacho"][0]["estado"] == "aprobada"


def test_una_modificacion_que_rompe_otra_propuesta_vuelve_a_preguntar(monkeypatch):
    # Reembolso del ítem 2 y reenvío del ítem 3. Si el reembolso pasa a incluir el 3,
    # el mismo ítem se reembolsaría y se reenviaría (POL-02.R3).
    estado = estado_del_caso(reembolso_parcial([2]), reenvio([3]))

    _, hojas = revisar(monkeypatch, estado,
                       {"decisiones": [modificar(0, {"item_ids": [2, 3]}),
                                       {"posicion": 1, "decision": "aprobar"}]},
                       {"decisiones": [{"posicion": 0, "decision": "aprobar"},
                                       {"posicion": 1, "decision": "aprobar"}]})

    assert "POL-02.R3" in hojas[1]["error"]
    assert "reship_items" in hojas[1]["error"]


# --- La forma de la decisión ---

@pytest.mark.parametrize(
    ("decision", "mensaje"),
    [
        (modificar(0, {"order_id": "otro-pedido"}), "No se pueden modificar order_id"),
        (modificar(0, {}), "hay que indicar los cambios"),
        ({"posicion": 0, "decision": "modificar", "cambios": {"item_ids": [3]}}, "comentario"),
        (modificar(0, {"item_ids": [3]}, comentario="ok"), "comentario"),
    ],
    ids=["campo-no-permitido", "sin-cambios", "sin-comentario", "comentario-corto"],
)
def test_validar_respuesta_humana_rechaza_modificaciones_mal_formadas(decision, mensaje):
    estado = estado_del_caso(reembolso_parcial([2, 3]))
    tareas_humanas = hitl.obtener_tareas_humanas(estado["tareas_despacho"])

    with pytest.raises(ValueError, match=mensaje):
        hitl.validar_respuesta_humana({"decisiones": [decision]}, tareas_humanas)


def test_la_propuesta_modificada_guarda_los_tipos_validados(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([1]))

    cambios, _ = revisar(monkeypatch, estado, {"decisiones": [modificar(0, {"item_ids": ["3"]})]})

    assert cambios["tareas_despacho"][0]["propuesta"]["datos"]["item_ids"] == [3]


def test_una_propuesta_rechazada_en_la_misma_respuesta_no_bloquea_la_modificacion(monkeypatch):
    # La persona rechaza el reenvío del ítem 2 y lo pasa al reembolso: R3 no debe contar ese reenvío.
    estado = estado_del_caso(reembolso_parcial([3]), reenvio([2]))

    cambios, hojas = revisar(monkeypatch, estado, {"decisiones": [
        modificar(0, {"item_ids": [2, 3]}),
        {"posicion": 1, "decision": "rechazar"},
    ]})

    assert len(hojas) == 1
    reembolso, reenvio_rechazado = cambios["tareas_despacho"]
    assert reembolso["estado"] == "modificada"
    assert reembolso["propuesta"]["datos"]["item_ids"] == [2, 3]
    assert reembolso["resultado"].monto_calculado == 700.0
    assert reenvio_rechazado["estado"] == "rechazada"


# --- Escalamientos: quien revisa es el último nivel ---

def respuesta(texto):
    return {"accion": "draft_customer_reply", "datos": {
        "tipo_reclamo": "faltan_items", "justificacion": JUSTIFICACION, "texto_respuesta": texto}}


def test_un_escalamiento_solo_se_rechaza():
    estado = estado_del_caso(escalamiento())
    tarea = hitl.obtener_tareas_humanas(estado["tareas_despacho"])[0]

    assert hitl.decisiones_posibles(tarea) == ["rechazar"]


def test_un_reembolso_sobre_el_tope_se_rechaza_o_se_modifica():
    estado = estado_del_caso(reembolso_parcial([1, 2]))
    tarea = hitl.obtener_tareas_humanas(estado["tareas_despacho"])[0]

    assert tarea["ruta"] == "escalar"
    assert hitl.decisiones_posibles(tarea) == ["rechazar", "modificar"]


def test_rechazar_resuelto_por_fuera_guarda_la_marca_y_el_comentario(monkeypatch):
    estado = estado_del_caso(escalamiento())
    comentario = "Llamé al cliente y el reenvío se coordina por fuera."

    cambios, _ = revisar(monkeypatch, estado, {"decisiones": [
        {"posicion": 0, "decision": "rechazar", "resuelto_por_fuera": True, "comentario": comentario},
    ]})

    tarea = cambios["tareas_despacho"][0]
    assert tarea["estado"] == "rechazada"
    assert tarea["resuelto_por_fuera"] is True
    assert tarea["comentario_humano"] == comentario


def test_resuelto_por_fuera_sin_comentario_vuelve_a_preguntar(monkeypatch):
    estado = estado_del_caso(escalamiento())

    cambios, hojas = revisar(monkeypatch, estado,
                             {"decisiones": [{"posicion": 0, "decision": "rechazar", "resuelto_por_fuera": True}]},
                             {"decisiones": [{"posicion": 0, "decision": "rechazar"}]})

    assert "comentario" in hojas[1]["error"]
    assert "resuelto_por_fuera" not in cambios["tareas_despacho"][0]


def test_confirmar_escalamiento_ya_no_existe(monkeypatch):
    estado = estado_del_caso(escalamiento())

    _, hojas = revisar(monkeypatch, estado,
                       {"decisiones": [{"posicion": 0, "decision": "confirmar_escalamiento"}]},
                       {"decisiones": [{"posicion": 0, "decision": "rechazar"}]})

    assert len(hojas) == 2


def test_el_caso_completo_escalado_se_puede_rechazar(monkeypatch):
    tarea = {"ruta": "escalar", "estado": "pendiente", "motivo": "reintentos_agotados",
             "rechazos_previos": [], "propuestas": [], "resultados": []}
    estado = {"tareas_despacho": [tarea], "propuestas": [], "resultados_validacion": []}

    cambios, _ = revisar(monkeypatch, estado, {"decisiones": [{"posicion": 0, "decision": "rechazar"}]})

    assert cambios["tareas_despacho"][0]["estado"] == "rechazada"


# --- La respuesta al cliente pasa por la persona si el caso ya pasa ---

def test_la_respuesta_aparece_en_la_hoja_si_hay_algo_para_aprobar(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([3]), respuesta("Olá! O reembolso do item está em análise."))

    _, hojas = revisar(monkeypatch, estado, {"decisiones": [
        {"posicion": 0, "decision": "aprobar"}, {"posicion": 1, "decision": "aprobar"},
    ]})

    hoja = hojas[0]["tareas_humanas"]
    assert [tarea["propuesta"]["accion"] for tarea in hoja] == ["issue_refund", "draft_customer_reply"]
    assert hoja[1]["decisiones_posibles"] == ["aprobar", "rechazar", "modificar"]
    assert hoja[1]["campos_modificables"] == ["texto_respuesta"]


def test_una_respuesta_sola_no_pasa_por_la_persona():
    estado = estado_del_caso(respuesta("Olá! Sentimos muito, estamos verificando o seu pedido."))

    assert hitl.obtener_tareas_humanas(estado["tareas_despacho"]) == []


def test_rechazar_un_reembolso_que_la_respuesta_menciona_vuelve_a_preguntar(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([3]), respuesta("Olá! O reembolso do item está em análise."))

    cambios, hojas = revisar(monkeypatch, estado,
                             {"decisiones": [{"posicion": 0, "decision": "rechazar"}, {"posicion": 1, "decision": "aprobar"}]},
                             {"decisiones": [{"posicion": 0, "decision": "rechazar"}, {"posicion": 1, "decision": "rechazar"}]})

    assert "POL-04.D2" in hojas[1]["error"]
    assert "draft_customer_reply, tarea 1 de la hoja" in hojas[1]["error"]
    assert [tarea["estado"] for tarea in cambios["tareas_despacho"]] == ["rechazada", "rechazada"]


def test_rechazar_el_reembolso_y_corregir_la_respuesta(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([3]), respuesta("Olá! O reembolso do item está em análise."))
    texto = "Olá! Sentimos muito. Verificamos o pedido e ele consta como entregue completo."

    cambios, hojas = revisar(monkeypatch, estado, {"decisiones": [
        {"posicion": 0, "decision": "rechazar"},
        modificar(1, {"texto_respuesta": texto}, comentario="El pedido llegó completo."),
    ]})

    assert len(hojas) == 1
    reembolso, mensaje = cambios["tareas_despacho"]
    assert reembolso["estado"] == "rechazada"
    assert mensaje["estado"] == "modificada"
    assert mensaje["propuesta"]["datos"]["texto_respuesta"] == texto


def test_un_mensaje_modificado_pasa_por_la_politica(monkeypatch):
    estado = estado_del_caso(reembolso_parcial([3]), respuesta("Olá! O reembolso do item está em análise."))

    _, hojas = revisar(monkeypatch, estado,
                       {"decisiones": [{"posicion": 0, "decision": "aprobar"},
                                       modificar(1, {"texto_respuesta": "Olá! Devolvemos R$ 300 amanhã."})]},
                       {"decisiones": [{"posicion": 0, "decision": "aprobar"}, {"posicion": 1, "decision": "aprobar"}]})

    assert "POL-04.D3" in hojas[1]["error"]


def test_un_comentario_que_no_es_texto_vuelve_a_preguntar(monkeypatch):
    estado = estado_del_caso(escalamiento())

    _, hojas = revisar(monkeypatch, estado,
                       {"decisiones": [{"posicion": 0, "decision": "rechazar", "comentario": 123}]},
                       {"decisiones": [{"posicion": 0, "decision": "rechazar"}]})

    assert "comentario" in hojas[1]["error"]


def test_el_nombre_de_quien_revisa_queda_en_el_estado(monkeypatch):
    estado = estado_del_caso(escalamiento())

    cambios, _ = revisar(monkeypatch, estado, {"revisor": "  Eche ", "decisiones": [{"posicion": 0, "decision": "rechazar"}]})

    assert cambios["revisor"] == "Eche"
