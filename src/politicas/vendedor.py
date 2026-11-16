# POL-03 · flag_seller: cuándo se admite señalar a un vendedor.

from src.politicas.parametros import MIN_MUESTRA_FLAG, MULTIPLO_TASA_FLAG
from src.politicas.resultado import Resultado, requiere_aprobacion, rechazada
from src.tools.acciones import FlagSeller


def buscar_vendedor(contexto: dict, seller_id: str) -> dict | None:
    # Devuelve el historial del vendedor si participa en el caso, o None si no está.
    for vendedor in contexto["sellers"]:
        if vendedor is not None and vendedor["seller_id"] == seller_id:
            return vendedor
    return None


def evaluar_senalar_vendedor(accion: FlagSeller, contexto: dict) -> Resultado:
    # F1: el vendedor tiene que participar en el caso.
    if not contexto["sellers"]:
        return rechazada("POL-03.F1", "El caso no tiene vendedores identificables (pedidos sin ítems): "
                         "no se puede señalar a nadie.")
    vendedor = buscar_vendedor(contexto, accion.seller_id)
    if vendedor is None:
        return rechazada("G-01", f"El vendedor {accion.seller_id} no participa en este caso.")

    # F2: elegir la métrica que propuso el LLM.
    if accion.metrica == "atraso":
        muestra = vendedor["delivered_orders"] + vendedor["overdue_orders"]
        tasa_vendedor = vendedor["seller_late_rate"]
        tasa_plataforma = vendedor["platform_late_rate"]
    else:
        muestra = vendedor["reviews"]
        tasa_vendedor = vendedor["seller_bad_review_rate"]
        tasa_plataforma = vendedor["platform_bad_review_rate"]

    evidencia = {
        "seller_id": accion.seller_id,
        "metrica": accion.metrica,
        "muestra": muestra,
        "tasa_vendedor": tasa_vendedor,
        "tasa_plataforma": tasa_plataforma,
        # Si hay varios vendedores, quien aprueba tiene que ver que la atribución puede ser incierta.
        "varios_vendedores_en_el_caso": len(contexto["sellers"]) > 1,
    }

    # F2 (muestra): con pocos datos, la tasa es ruido. El vendedor queda "en observación".
    if muestra < MIN_MUESTRA_FLAG or tasa_vendedor is None:
        return rechazada("POL-03.F2", f"El vendedor tiene {muestra} datos y el mínimo para señalarlo es "
                         f"{MIN_MUESTRA_FLAG}. No lo señales: si ves un patrón, mencionalo en la "
                         "justificación de otra acción.", evidencia=evidencia)
    if not tasa_plataforma:
        return rechazada("POL-03.F2", "No hay una tasa de la plataforma para comparar.", evidencia=evidencia)

    # F2 (patrón): la tasa del vendedor tiene que ser al menos el múltiplo de la plataforma.
    umbral = round(MULTIPLO_TASA_FLAG * tasa_plataforma, 3)
    if tasa_vendedor < umbral:
        return rechazada("POL-03.F2", f"La tasa del vendedor ({tasa_vendedor}) no llega a {MULTIPLO_TASA_FLAG} "
                         f"veces la de la plataforma ({umbral}): no hay patrón suficiente.",
                         evidencia=evidencia)

    return requiere_aprobacion("POL-03.F2", f"Tasa del vendedor {tasa_vendedor} contra {tasa_plataforma} de la "
                               "plataforma. Alerta interna admitida; requiere revisión humana.",
                               evidencia=evidencia)