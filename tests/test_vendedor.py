from src.politicas.vendedor import evaluar_senalar_vendedor
from src.tools.acciones import FlagSeller


# --- Datos de prueba ---

def vendedor_de_prueba(seller_id="vendedor1", **cambios) -> dict:
    # Mismos campos que devuelve get_seller_history(). Por defecto: patrón claro de reseñas malas.
    vendedor = {
        "seller_id": seller_id,
        "orders": 40,
        "delivered_orders": 30,
        "overdue_orders": 2,
        "seller_late_rate": 0.10,
        "platform_late_rate": 0.08,
        "reviews": 25,
        "seller_bad_review_rate": 0.34,
        "platform_bad_review_rate": 0.15,
        "recent_bad_reviews": [],
    }
    vendedor.update(cambios)
    return vendedor


def contexto_con(*vendedores) -> dict:
    return {"sellers": list(vendedores)}


def senalar(metrica: str, seller_id="vendedor1") -> FlagSeller:
    return FlagSeller(seller_id=seller_id, metrica=metrica, tipo_reclamo="faltan_items",
                      justificacion="El vendedor tiene muchas reseñas malas por faltantes.")


def test_patron_de_resenas_malas_requiere_aprobacion():
    resultado = evaluar_senalar_vendedor(senalar("resenas_malas"), contexto_con(vendedor_de_prueba()))
    assert resultado.decision == "requiere_aprobacion"


def test_tasa_por_debajo_del_multiplo_se_rechaza():
    vendedor = vendedor_de_prueba(seller_bad_review_rate=0.18)  # 0,18 contra 0,15
    resultado = evaluar_senalar_vendedor(senalar("resenas_malas"), contexto_con(vendedor))
    assert resultado.decision == "rechazada"
    assert resultado.ruta == "rechazar"
    assert resultado.politica_id == "POL-03.F2"


def test_poca_muestra_no_permite_senalar():
    vendedor = vendedor_de_prueba(reviews=8, seller_bad_review_rate=None)
    resultado = evaluar_senalar_vendedor(senalar("resenas_malas"), contexto_con(vendedor))
    assert resultado.decision == "rechazada"
    assert resultado.ruta == "rechazar"  # no escala el caso: el vendedor queda en observación
    assert resultado.politica_id == "POL-03.F2"


def test_patron_de_atraso_requiere_aprobacion():
    vendedor = vendedor_de_prueba(seller_late_rate=0.24)  # 0,24 contra 0,08
    resultado = evaluar_senalar_vendedor(senalar("atraso"), contexto_con(vendedor))
    assert resultado.decision == "requiere_aprobacion"


def test_vendedor_que_no_es_del_caso_se_rechaza():
    resultado = evaluar_senalar_vendedor(senalar("resenas_malas", "otro"), contexto_con(vendedor_de_prueba()))
    assert resultado.politica_id == "G-01"
    assert resultado.ruta == "rechazar"


def test_caso_sin_vendedores_se_rechaza():
    resultado = evaluar_senalar_vendedor(senalar("resenas_malas"), contexto_con())
    assert resultado.politica_id == "POL-03.F1"
    assert resultado.ruta == "rechazar"


def test_caso_con_varios_vendedores_lo_marca_en_la_evidencia():
    contexto = contexto_con(vendedor_de_prueba(), vendedor_de_prueba("vendedor2"))
    resultado = evaluar_senalar_vendedor(senalar("resenas_malas"), contexto)
    assert resultado.evidencia["varios_vendedores_en_el_caso"] is True