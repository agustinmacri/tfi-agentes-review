# Tests de la cola de casos. Usan la base real dentro de una transacción que se deshace.

from datetime import date

import pytest

from src import cola
from src.database.connection import get_connection


@pytest.fixture
def conexion():
    with get_connection() as conexion:
        yield conexion
        conexion.rollback()


def test_simular_dia_avanza_al_siguiente_dia_con_resenas_malas(conexion):
    cola.fijar_fecha(conexion, date(2018, 3, 20))

    dia, _ = cola.simular_dia(conexion)

    assert dia == date(2018, 3, 21)
    assert cola.fecha_simulada(conexion) == dia
    encolada = conexion.execute(
        "SELECT status FROM app.cases WHERE review_id = '00397dc753e8c52a2dd4d73a20b88ae7'"
    ).fetchone()
    assert encolada is not None


def test_solo_encola_resenas_de_una_o_dos_estrellas(conexion):
    cola.fijar_fecha(conexion, date(2018, 3, 20))
    dia, _ = cola.simular_dia(conexion)

    puntajes = conexion.execute(
        """
        SELECT DISTINCT r.review_score
        FROM app.cases c JOIN olist.order_reviews r USING (review_id)
        WHERE CAST(r.review_creation_date AS DATE) = %s
        """,
        (dia,),
    ).fetchall()
    assert {puntaje for (puntaje,) in puntajes} <= {1, 2}


def test_simular_el_mismo_dia_dos_veces_no_duplica(conexion):
    cola.fijar_fecha(conexion, date(2018, 3, 20))
    cola.simular_dia(conexion)
    cola.fijar_fecha(conexion, date(2018, 3, 20))

    _, nuevos = cola.simular_dia(conexion)

    assert nuevos == 0


def test_tomar_siguiente_marca_el_caso_en_curso(conexion):
    cola.fijar_fecha(conexion, date(2018, 3, 20))
    cola.simular_dia(conexion)

    review_id = cola.tomar_siguiente(conexion)

    estado = conexion.execute("SELECT status FROM app.cases WHERE review_id = %s", (review_id,)).fetchone()[0]
    assert estado == "in_progress"


def test_un_caso_fallido_vuelve_a_la_cola(conexion):
    cola.fijar_fecha(conexion, date(2018, 3, 20))
    cola.simular_dia(conexion)
    review_id = cola.tomar_siguiente(conexion)
    cola.marcar_fallido(conexion, review_id, "ClientError: 429 RESOURCE_EXHAUSTED")

    cola.reencolar(conexion, review_id)

    estado = conexion.execute("SELECT status FROM app.cases WHERE review_id = %s", (review_id,)).fetchone()[0]
    assert estado == "pending"
