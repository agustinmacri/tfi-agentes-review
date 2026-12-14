# Tests de app.cases y app.actions. Usan la base real dentro de una transacción que se deshace.

import pytest

import src.agente.hitl as hitl
from src.agente.persistencia import registrar_decisiones, registrar_propuestas
from src.database.connection import get_connection
from tests.test_hitl_modificar import escalamiento, estado_del_caso, modificar, reembolso_parcial, respuesta


RESENA = "resena-de-prueba-persistencia"


@pytest.fixture
def conexion():
    with get_connection() as conexion:
        yield conexion
        conexion.rollback()


def acciones(conexion):
    return conexion.execute(
        """
        SELECT a.indice, a.action_type, a.status, a.politica_id, a.monto, a.decided_by,
               a.comentario, a.resuelto_por_fuera, a.final_params
        FROM app.actions a JOIN app.cases c USING (case_id)
        WHERE c.review_id = %s ORDER BY a.indice
        """,
        (RESENA,),
    ).fetchall()


def estado_caso(conexion):
    return conexion.execute("SELECT status FROM app.cases WHERE review_id = %s", (RESENA,)).fetchone()[0]


def caso(*propuestas):
    return {**estado_del_caso(*propuestas), "id_resena": RESENA, "stop_reason": "final", "intentos": 1}


def test_las_propuestas_quedan_pendientes_de_la_persona(conexion):
    registrar_propuestas(conexion, caso(reembolso_parcial([3]), respuesta("Olá! O reembolso está em análise.")))

    assert estado_caso(conexion) == "awaiting_approval"
    reembolso, mensaje = acciones(conexion)
    assert reembolso[:5] == (0, "refund", "pending_approval", "POL-01.P", 300)
    assert mensaje[:3] == (1, "reply", "pending_approval")


def test_un_caso_sin_nada_para_la_persona_queda_terminado(conexion):
    registrar_propuestas(conexion, caso(respuesta("Olá! Sentimos muito, estamos verificando o seu pedido.")))

    assert estado_caso(conexion) == "done"
    (mensaje,) = acciones(conexion)
    assert mensaje[2] == "approved" and mensaje[5] == "auto"


def test_registrar_dos_veces_no_duplica(conexion):
    estado = caso(reembolso_parcial([3]))
    registrar_propuestas(conexion, estado)
    registrar_propuestas(conexion, estado)

    assert len(acciones(conexion)) == 1


def test_las_decisiones_quedan_guardadas(monkeypatch, conexion):
    estado = caso(reembolso_parcial([1]), respuesta("Olá! O reembolso está em análise."))
    registrar_propuestas(conexion, estado)
    respuestas = [{"decisiones": [
        modificar(0, {"item_ids": [3]}),
        {"posicion": 1, "decision": "aprobar"},
    ]}]
    monkeypatch.setattr(hitl, "interrupt", lambda datos: respuestas.pop(0))
    estado.update(hitl.revisar_tareas_humanas(estado))

    registrar_decisiones(conexion, estado, revisor="eche")

    assert estado_caso(conexion) == "done"
    reembolso, mensaje = acciones(conexion)
    assert reembolso[2] == "approved" and reembolso[5] == "eche"
    assert reembolso[4] == 300 and reembolso[8]["item_ids"] == [3]
    assert reembolso[6] == "El cliente confirmó por teléfono qué ítem falta."
    assert mensaje[2] == "approved" and mensaje[8] is None


def test_un_rechazo_resuelto_por_fuera(monkeypatch, conexion):
    estado = caso(escalamiento())
    registrar_propuestas(conexion, estado)
    monkeypatch.setattr(hitl, "interrupt", lambda datos: {"decisiones": [
        {"posicion": 0, "decision": "rechazar", "resuelto_por_fuera": True, "comentario": "Lo resuelvo por teléfono."},
    ]})
    estado.update(hitl.revisar_tareas_humanas(estado))

    registrar_decisiones(conexion, estado)

    (escalada,) = acciones(conexion)
    assert escalada[1:3] == ("escalate", "rejected")
    assert escalada[7] is True


def test_el_caso_completo_escalado_se_guarda_con_su_historial(conexion):
    tarea = {"ruta": "escalar", "estado": "pendiente", "motivo": "reintentos_agotados",
             "rechazos_previos": [{"intento": 1, "politica_id": "POL-01.T1"}], "propuestas": [], "resultados": []}
    registrar_propuestas(conexion, {"id_resena": RESENA, "tareas_despacho": [tarea],
                                    "stop_reason": "max_reintentos", "intentos": 3})

    (escalada,) = acciones(conexion)
    assert escalada[:4] == (-1, "escalate", "pending_approval", "G-05")


def test_el_caso_guarda_intentos_motivo_de_fin_modelo_y_version_del_prompt(conexion):
    estado = {**caso(reembolso_parcial([3])), "intentos": 2, "stop_reason": "final",
              "modelo": "gemini-de-prueba", "version_prompt": "abcd1234"}

    registrar_propuestas(conexion, estado)

    fila = conexion.execute(
        "SELECT intentos, stop_reason, modelo, version_prompt FROM app.cases WHERE review_id = %s", (RESENA,)
    ).fetchone()
    assert fila == (2, "final", "gemini-de-prueba", "abcd1234")


def test_sin_modelo_en_el_estado_queda_vacio(conexion):
    registrar_propuestas(conexion, caso(reembolso_parcial([3])))

    modelo = conexion.execute("SELECT modelo FROM app.cases WHERE review_id = %s", (RESENA,)).fetchone()[0]
    assert modelo is None
