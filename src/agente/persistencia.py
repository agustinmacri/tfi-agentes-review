# Guarda en app.cases y app.actions lo que propuso el agente y lo que decidió la persona.
# Las funciones reciben la conexión: el nodo confirma la transacción y los tests la deshacen.

import json

from psycopg.types.json import Jsonb

from src.agente.hitl import obtener_tareas_humanas
from src.database.connection import get_connection


TIPO_ACCION = {
    "issue_refund": "refund",
    "reship_items": "reship",
    "flag_seller": "flag_seller",
    "draft_customer_reply": "reply",
    "escalate_to_human": "escalate",
    "close_without_action": "close",
}

# Estado de la tarea después de la revisión → estado de la acción.
ESTADO_ACCION = {"aprobada": "approved", "modificada": "approved", "rechazada": "rejected"}

# El escalamiento del caso completo no es una propuesta: se guarda con este índice.
INDICE_CASO_COMPLETO = -1


def _json(valor):
    return Jsonb(valor, dumps=lambda v: json.dumps(v, ensure_ascii=False, default=str))


def _fila(tarea, humana):
    """La fila de app.actions de una tarea, tal como quedó después de la política."""
    if "indice" not in tarea:
        return {
            "indice": INDICE_CASO_COMPLETO,
            "action_type": "escalate",
            "params": {"rechazos_previos": tarea["rechazos_previos"], "propuestas": tarea["propuestas"]},
            "reasoning": "El agente agotó los reintentos sin una propuesta que cumpla la política.",
            "politica_id": "G-05",
            "motivo_politica": tarea.get("motivo"),
            "monto": None,
            "humana": True,
        }
    propuesta, resultado = tarea["propuesta"], tarea["resultado"]
    return {
        "indice": tarea["indice"],
        "action_type": TIPO_ACCION[propuesta["accion"]],
        "params": propuesta["datos"],
        "reasoning": propuesta["datos"].get("justificacion"),
        "politica_id": resultado.politica_id,
        "motivo_politica": resultado.motivo,
        "monto": resultado.monto_calculado,
        "humana": humana,
    }


def registrar_propuestas(conexion, estado):
    """Crea o actualiza el caso y una acción por tarea. Devuelve el case_id.

    Las tareas que van a una persona quedan en pending_approval; las automáticas, aprobadas.
    """
    tareas = estado.get("tareas_despacho", [])
    humanas = {id(tarea) for tarea in obtener_tareas_humanas(tareas)}
    estado_caso = "awaiting_approval" if humanas else "done"
    resumen = f"{estado.get('stop_reason')}; intentos: {estado.get('intentos', 0)}"

    case_id = conexion.execute(
        """
        INSERT INTO app.cases (review_id, status, agent_summary, finished_at, intentos, stop_reason, modelo,
                               version_prompt)
        VALUES (%(review_id)s, %(status)s, %(resumen)s, CASE WHEN %(status)s = 'done' THEN now() END,
                %(intentos)s, %(stop_reason)s, %(modelo)s, %(version_prompt)s)
        ON CONFLICT (review_id) DO UPDATE
            SET status = EXCLUDED.status, agent_summary = EXCLUDED.agent_summary, finished_at = EXCLUDED.finished_at,
                intentos = EXCLUDED.intentos, stop_reason = EXCLUDED.stop_reason, modelo = EXCLUDED.modelo,
                version_prompt = EXCLUDED.version_prompt
        RETURNING case_id
        """,
        {
            "review_id": estado["id_resena"],
            "status": estado_caso,
            "resumen": resumen,
            "intentos": estado.get("intentos"),
            "stop_reason": estado.get("stop_reason"),
            "modelo": estado.get("modelo"),
            "version_prompt": estado.get("version_prompt"),
        },
    ).fetchone()[0]

    for tarea in tareas:
        fila = _fila(tarea, id(tarea) in humanas)
        conexion.execute(
            """
            INSERT INTO app.actions (case_id, indice, action_type, params, reasoning, politica_id,
                                     motivo_politica, monto, status, decided_by, decided_at)
            VALUES (%(case_id)s, %(indice)s, %(action_type)s, %(params)s, %(reasoning)s, %(politica_id)s,
                    %(motivo_politica)s, %(monto)s, %(status)s, %(decided_by)s,
                    CASE WHEN %(status)s = 'approved' THEN now() END)
            ON CONFLICT (case_id, indice) DO UPDATE
                SET action_type = EXCLUDED.action_type, params = EXCLUDED.params, reasoning = EXCLUDED.reasoning,
                    politica_id = EXCLUDED.politica_id, motivo_politica = EXCLUDED.motivo_politica,
                    monto = EXCLUDED.monto, status = EXCLUDED.status, decided_by = EXCLUDED.decided_by,
                    decided_at = EXCLUDED.decided_at, final_params = NULL, comentario = NULL,
                    resuelto_por_fuera = FALSE
            """,
            {
                **fila,
                "case_id": case_id,
                "params": _json(fila["params"]),
                "status": "pending_approval" if fila["humana"] else "approved",
                "decided_by": None if fila["humana"] else "auto",
            },
        )
    return case_id


def registrar_decisiones(conexion, estado, revisor="revisor"):
    """Guarda las decisiones de la persona en las acciones del caso y lo da por terminado."""
    case_id = conexion.execute(
        "SELECT case_id FROM app.cases WHERE review_id = %s", (estado["id_resena"],)
    ).fetchone()[0]

    for tarea in estado.get("tareas_despacho", []):
        if tarea["estado"] not in ESTADO_ACCION:
            continue
        modificada = tarea["estado"] == "modificada"
        conexion.execute(
            """
            UPDATE app.actions
            SET status = %(status)s, decided_by = %(revisor)s, decided_at = now(),
                final_params = %(final_params)s, comentario = %(comentario)s,
                resuelto_por_fuera = %(resuelto_por_fuera)s,
                politica_id = COALESCE(%(politica_id)s, politica_id),
                motivo_politica = COALESCE(%(motivo_politica)s, motivo_politica),
                monto = CASE WHEN %(modificada)s THEN %(monto)s ELSE monto END
            WHERE case_id = %(case_id)s AND indice = %(indice)s
            """,
            {
                "status": ESTADO_ACCION[tarea["estado"]],
                "revisor": revisor,
                "final_params": _json(tarea["propuesta"]["datos"]) if modificada else None,
                "comentario": tarea.get("comentario_humano"),
                "resuelto_por_fuera": tarea.get("resuelto_por_fuera", False),
                "politica_id": tarea["resultado"].politica_id if modificada else None,
                "motivo_politica": tarea["resultado"].motivo if modificada else None,
                "monto": tarea["resultado"].monto_calculado if modificada else None,
                "modificada": modificada,
                "case_id": case_id,
                "indice": tarea.get("indice", INDICE_CASO_COMPLETO),
            },
        )

    conexion.execute(
        "UPDATE app.cases SET status = 'done', finished_at = now() WHERE case_id = %s", (case_id,)
    )
    return case_id


# --- Nodos del grafo: cada uno abre su conexión y confirma al terminar ---

def nodo_registrar_propuestas(estado):
    with get_connection() as conexion:
        registrar_propuestas(conexion, estado)
    return {}


def nodo_registrar_decisiones(estado):
    with get_connection() as conexion:
        registrar_decisiones(conexion, estado, revisor=estado.get("revisor", "revisor"))
    return {}
