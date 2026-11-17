# El validador: recibe lo que propuso el LLM y devuelve la decisión de la política.
# Es el único punto de entrada: el agente no llama a las reglas sueltas, llama acá.

from pydantic import ValidationError

from src.politicas.reembolso import evaluar_reembolso
from src.politicas.reenvio import evaluar_reenvio
from src.politicas.vendedor import evaluar_senalar_vendedor
from src.politicas.sin_costo import evaluar_respuesta, evaluar_escalamiento, evaluar_cierre
from src.politicas.resultado import Resultado, rechazada, informacion_insuficiente
from src.tools.acciones import ACCIONES


# G-02: si la reseña no tiene pedidos, solo se puede responder o escalar.
ACCIONES_SIN_PEDIDO = {"draft_customer_reply", "escalate_to_human"}


def validar_accion(nombre: str, datos: dict, contexto: dict,
                   acciones_del_caso: set[str] = frozenset()) -> Resultado:
    # 1. La acción tiene que existir.
    if nombre not in ACCIONES:
        return rechazada("VAL-01", f"La acción '{nombre}' no existe. Las acciones posibles son: "
                         f"{', '.join(ACCIONES)}.")

    # 2. La ficha tiene que estar bien completada (Pydantic controla la forma).
    try:
        ficha = ACCIONES[nombre].model_validate(datos)
    except ValidationError as error:
        problemas = "; ".join(f"{'.'.join(str(parte) for parte in e['loc'])}: {e['msg']}"
                              for e in error.errors())
        return rechazada("VAL-02", f"La ficha de {nombre} está mal completada: {problemas}")

    # 3. G-02: sin pedidos, solo responder o escalar.
    if contexto["orders_missing"] and nombre not in ACCIONES_SIN_PEDIDO:
        return informacion_insuficiente("G-02", "La reseña no tiene pedidos anteriores a su fecha: "
                                        "solo se puede responder o escalar.")

    # 4. La política de cada acción.
    if nombre == "issue_refund":
        return evaluar_reembolso(ficha, contexto)
    if nombre == "reship_items":
        return evaluar_reenvio(ficha, contexto)
    if nombre == "flag_seller":
        return evaluar_senalar_vendedor(ficha, contexto)
    if nombre == "draft_customer_reply":
        return evaluar_respuesta(ficha, contexto, acciones_del_caso)
    if nombre == "escalate_to_human":
        return evaluar_escalamiento(ficha, contexto, acciones_del_caso)
    if nombre == "close_without_action":
        return evaluar_cierre(ficha, contexto, acciones_del_caso)   
    raise ValueError(f"Acción sin política asignada: {nombre}")


def validar_caso(propuestas: list[dict], contexto: dict) -> list[Resultado]:
    # Valida todas las acciones propuestas para un caso, mirándolas juntas.
    # Cada propuesta tiene la forma {"accion": "issue_refund", "datos": {...}}.
    acciones_del_caso = {p["accion"] for p in propuestas}

    resultados = [validar_accion(p["accion"], p["datos"], contexto, acciones_del_caso)
                  for p in propuestas]

    # R3: un ítem no se puede reembolsar y reenviar a la vez.
    reembolsados = _items_reembolsados(propuestas, resultados, contexto)
    for i, propuesta in enumerate(propuestas):
        if propuesta["accion"] != "reship_items" or resultados[i].decision == "rechazada":
            continue
        pedido = propuesta["datos"]["order_id"]
        repetidos = set(propuesta["datos"]["item_ids"]) & reembolsados.get(pedido, set())
        if repetidos:
            resultados[i] = rechazada("POL-02.R3", f"Los ítems {sorted(repetidos)} ya tienen un reembolso "
                                      "propuesto: o se reembolsan o se reenvían, no las dos cosas.")

    # Pendiente G-04 (duplicados): requiere consultar app.actions, cuando el agente empiece a escribir ahí.
    return resultados


def _items_reembolsados(propuestas: list[dict], resultados: list[Resultado], contexto: dict) -> dict:
    # Para cada pedido, los ítems con un reembolso admitido. Un reembolso total cubre todos.
    reembolsados = {}
    # Solo se descartan los rechazados: uno pendiente (aprobar/escalar) todavía se puede pagar.
    for propuesta, resultado in zip(propuestas, resultados):
        if propuesta["accion"] != "issue_refund" or resultado.decision == "rechazada":
            continue
        datos = propuesta["datos"]
        if datos["tipo_reembolso"] == "total":
            pedido = next(p for p in contexto["orders"] if p["order_id"] == datos["order_id"])
            items = {item["order_item_id"] for item in pedido["items"]}
        else:
            items = set(datos["item_ids"])
        reembolsados.setdefault(datos["order_id"], set()).update(items)
    return reembolsados