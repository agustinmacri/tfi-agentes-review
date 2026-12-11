# Cola de casos. Los datos son de 2018: un reloj simulado carga las reseñas malas de cada día
# como casos pendientes, y el agente los procesa de a uno (cada caso, una llamada a Gemini).

import os
from contextlib import contextmanager, nullcontext
from uuid import uuid4
from urllib.parse import quote

from langgraph.types import Command

from src.agente.hitl import abrir_checkpointer_postgres
from src.agente.orquestador_gemini import crear_agente_gemini
from src.database.connection import get_connection


# El disparador: una reseña con este puntaje o menos se convierte en caso.
PUNTAJE_MAXIMO = 2


def fecha_simulada(conexion):
    fila = conexion.execute("SELECT fecha FROM app.reloj").fetchone()
    return fila[0] if fila else None


def fijar_fecha(conexion, fecha):
    """Pone el reloj en una fecha: el próximo día simulado será el siguiente con reseñas malas."""
    conexion.execute(
        "INSERT INTO app.reloj (fecha) VALUES (%s) ON CONFLICT (id) DO UPDATE SET fecha = EXCLUDED.fecha",
        (fecha,),
    )


def simular_dia(conexion):
    """Avanza el reloj al siguiente día con reseñas malas y las encola. Devuelve (fecha, casos nuevos)."""
    actual = fecha_simulada(conexion)
    dia = conexion.execute(
        """
        SELECT MIN(CAST(review_creation_date AS DATE))
        FROM olist.order_reviews
        WHERE review_score <= %s
            AND (CAST(%s AS DATE) IS NULL OR CAST(review_creation_date AS DATE) > CAST(%s AS DATE))
        """,
        (PUNTAJE_MAXIMO, actual, actual),
    ).fetchone()[0]
    if dia is None:
        return actual, 0

    fijar_fecha(conexion, dia)
    nuevos = conexion.execute(
        """
        INSERT INTO app.cases (review_id)
        SELECT DISTINCT review_id
        FROM olist.order_reviews
        WHERE review_score <= %s AND CAST(review_creation_date AS DATE) = %s
        ON CONFLICT (review_id) DO NOTHING
        RETURNING case_id
        """,
        (PUNTAJE_MAXIMO, dia),
    ).fetchall()
    return dia, len(nuevos)


def tomar_siguiente(conexion):
    """Marca en curso el caso pendiente más viejo y devuelve su review_id (None si no hay)."""
    fila = conexion.execute(
        """
        UPDATE app.cases SET status = 'in_progress'
        WHERE case_id = (
            SELECT case_id FROM app.cases WHERE status = 'pending'
            ORDER BY case_id LIMIT 1 FOR UPDATE SKIP LOCKED
        )
        RETURNING review_id
        """
    ).fetchone()
    return fila[0] if fila else None


def marcar_fallido(conexion, review_id, motivo):
    conexion.execute(
        "UPDATE app.cases SET status = 'failed', agent_summary = %s, finished_at = now() WHERE review_id = %s",
        (motivo[:500], review_id),
    )


def reencolar(conexion, review_id):
    """Devuelve a la cola un caso que falló (por ejemplo, por la cuota de Gemini) o que quedó trabado
    en curso (la app se cerró a mitad de camino)."""
    conexion.execute(
        """
        UPDATE app.cases SET status = 'pending', finished_at = NULL
        WHERE review_id = %s AND status IN ('failed', 'in_progress')
        """,
        (review_id,),
    )


def hilo_del_caso(conexion, review_id):
    fila = conexion.execute("SELECT thread_id FROM app.cases WHERE review_id = %s", (review_id,)).fetchone()
    return fila[0] if fila else None


def _nuevo_hilo(conexion, review_id):
    """Un hilo de LangGraph por procesamiento. Reusar el del intento anterior arrastraría su estado
    (intentos y rechazos). Las acciones del intento anterior quedan retiradas."""
    hilo = f"{review_id}:{uuid4().hex[:8]}"
    conexion.execute("UPDATE app.cases SET thread_id = %s WHERE review_id = %s", (hilo, review_id))
    conexion.execute(
        """
        UPDATE app.actions SET status = 'rejected', decided_by = 'reproceso', decided_at = now()
        WHERE case_id = (SELECT case_id FROM app.cases WHERE review_id = %s)
        """,
        (review_id,),
    )
    return hilo


# --- Procesar con el agente ---

def _config(hilo):
    return {"configurable": {"thread_id": hilo}}


def _conexion(conexion):
    # Los tests pasan su conexión (y deshacen); la app abre una y confirma.
    return nullcontext(conexion) if conexion is not None else get_connection()


def procesar_caso(agente, review_id, conexion=None):
    """Corre el agente sobre un caso, en un hilo nuevo. Si falla, el caso queda en failed y el error
    se propaga."""
    with _conexion(conexion) as c:
        hilo = _nuevo_hilo(c, review_id)
    try:
        resultado = agente.invoke({"id_resena": review_id, "contexto_caso": None}, _config(hilo))
    except Exception as error:
        with _conexion(conexion) as c:
            marcar_fallido(c, review_id, f"{type(error).__name__}: {error}")
        raise
    if not resultado.get("tareas_despacho"):
        with _conexion(conexion) as c:
            marcar_fallido(c, review_id, "La reseña no tiene contexto para analizar.")
    return resultado


def procesar_siguiente(agente):
    """Toma el siguiente caso pendiente y lo procesa. Devuelve (review_id, resultado) o None."""
    with get_connection() as conexion:
        review_id = tomar_siguiente(conexion)
    if review_id is None:
        return None
    return review_id, procesar_caso(agente, review_id)


def reanudar_caso(agente, review_id, respuesta):
    """Le pasa al caso pausado la respuesta de quien revisa: {"decisiones": [...]}."""
    with get_connection() as conexion:
        hilo = hilo_del_caso(conexion, review_id)
    return agente.invoke(Command(resume=respuesta), _config(hilo))


# --- El agente con checkpoints y persistencia ---

def dsn_checkpoints():
    """Conexión del rol agent, apuntando al esquema donde LangGraph guarda los checkpoints."""
    return (
        f"postgresql://{quote(os.environ['AGENT_DB_USER'])}:{quote(os.environ['AGENT_DB_PASSWORD'])}"
        f"@{os.getenv('POSTGRES_HOST', 'localhost')}:{os.getenv('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}?options=-csearch_path%3Dcheckpoints"
    )


@contextmanager
def abrir_agente(funcion_agente=crear_agente_gemini):
    """El agente que usa la app: pausa para la revisión humana y guarda todo en la base."""
    with abrir_checkpointer_postgres(dsn_checkpoints()) as checkpointer:
        checkpointer.setup()
        yield funcion_agente(checkpointer=checkpointer, persistir=True)
