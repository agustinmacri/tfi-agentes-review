# Qué caso mostrar cuando la persona aprieta "Siguiente".


def siguiente_caso(actual, casos):
    """casos: (review_id, status) en el orden de la lista. Primero los que esperan revisión; si no
    queda ninguno, el pendiente que sigue al actual (al llegar al final, vuelve al principio)."""
    otros = [(review_id, estado) for review_id, estado in casos if review_id != actual]
    para_revisar = [review_id for review_id, estado in otros if estado == "awaiting_approval"]
    estado_actual = dict(casos).get(actual)
    if para_revisar and estado_actual != "awaiting_approval":
        return para_revisar[0]
    elegibles = [review_id for review_id, estado in casos if estado in ("awaiting_approval", "pending")]
    if actual in elegibles:
        posicion = elegibles.index(actual)
        elegibles = elegibles[posicion + 1:] + elegibles[:posicion]
    return elegibles[0] if elegibles else None
