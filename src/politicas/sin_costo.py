# POL-04, POL-05 y POL-06: las acciones que no cuestan plata.
# Las tres reciben, además, los nombres de las otras acciones propuestas en el mismo caso,
# porque sus reglas dependen de lo que se propuso al lado.

import re

from src.politicas.reglas import esta_vencido
from src.politicas.resultado import (
    Resultado,
    permitida,
    rechazada,
    informacion_insuficiente,
)
from src.tools.acciones import DraftCustomerReply, EscalateToHuman, CloseWithoutAction


# --- POL-04 · draft_customer_reply ---

# Palabras en portugués que prometen un reembolso o un reenvío.
PALABRAS_REEMBOLSO = ("estorn", "reembols", "dinheiro", "devolução do valor", "devolver o valor")
PALABRAS_REENVIO = ("reenvi", "novo envio", "novo produto", "outro produto", "troca")
PATRON_MONTO_O_FECHA = re.compile(r"r\$|\breais\b|\d{1,2}/\d{1,2}|\d+\s*(dias?|horas?|h\b|semanas?)|\bdia \d{1,2}\b")


def evaluar_respuesta(accion: DraftCustomerReply, contexto: dict,
                      acciones_del_caso: set[str] = frozenset()) -> Resultado:
    texto = accion.texto_respuesta.lower()
    menciona_reembolso = any(palabra in texto for palabra in PALABRAS_REEMBOLSO)
    menciona_reenvio = any(palabra in texto for palabra in PALABRAS_REENVIO)

    # D2: no prometer acciones que no se propusieron.
    if menciona_reembolso and "issue_refund" not in acciones_del_caso:
        return rechazada("POL-04.D2", "La respuesta menciona un reembolso, pero no se propuso ninguno. "
                         "Reescribila sin prometerlo.")
    if menciona_reenvio and "reship_items" not in acciones_del_caso:
        return rechazada("POL-04.D2", "La respuesta menciona un reenvío, pero no se propuso ninguno. "
                         "Reescribila sin prometerlo.")

    # D2: si se propusieron, todavía no están aprobados: van "em análise".
    if (menciona_reembolso or menciona_reenvio) and "análise" not in texto:
        return rechazada("POL-04.D2", "La respuesta presenta como hecho algo que todavía no se aprobó. "
                         "Decí que está 'em análise'.")

    # D3: sin montos ni fechas.
    if PATRON_MONTO_O_FECHA.search(texto):
        return rechazada("POL-04.D3", "La respuesta no puede incluir montos ni fechas. Reescribila sin ellos.")

    return permitida("POL-04", "Borrador de respuesta admitido; lo revisa una persona antes de enviarse.")


# --- POL-05 · escalate_to_human ---

def evaluar_escalamiento(accion: EscalateToHuman, contexto: dict,
                         acciones_del_caso: set[str] = frozenset()) -> Resultado:
    # El motivo y lo pendiente de verificar ya los exige la ficha (Pydantic).
    # Escalar siempre está permitido: la decisión es "permitida" y la ruta, "escalar".
    return Resultado(decision="permitida", ruta="escalar", politica_id="POL-05",
                     motivo=f"Caso derivado a una persona. Motivo: {accion.motivo}.",
                     evidencia={"motivo": accion.motivo,
                                "pendiente_de_verificar": accion.pendiente_de_verificar})


# --- POL-06 · close_without_action ---

# Acciones que no se pueden combinar con "cerrar sin acción".
ACCIONES_INCOMPATIBLES_CON_CIERRE = {"issue_refund", "reship_items", "flag_seller", "escalate_to_human"}


def evaluar_cierre(accion: CloseWithoutAction, contexto: dict,
                   acciones_del_caso: set[str] = frozenset()) -> Resultado:
    # C2: con datos faltantes no se cierra, se escala.
    if contexto["orders_missing"] or any(p["items_missing"] for p in contexto["orders"]):
        return informacion_insuficiente("POL-06.C2", "Faltan datos del pedido: no se puede cerrar el caso "
                                        "sin que lo revise una persona.")

    # C1: un pedido vencido sin entregar es un problema pendiente.
    if any(esta_vencido(p, contexto["as_of"]) for p in contexto["orders"]):
        return rechazada("POL-06.C1", "Hay un pedido vencido sin entregar: no se puede cerrar sin acción. "
                         "Corresponde una respuesta de seguimiento o un reembolso.")

    # C4: cerrar sin acción contradice cualquier otra acción con costo o un escalamiento.
    incompatibles = acciones_del_caso & ACCIONES_INCOMPATIBLES_CON_CIERRE
    if incompatibles:
        return rechazada("POL-06.C4", f"No se puede cerrar sin acción si también se propuso: "
                         f"{', '.join(sorted(incompatibles))}.")

    # El motivo "sin texto" solo vale si la reseña de verdad no tiene texto.
    if accion.motivo == "sin_texto_sin_incidencia" and contexto["review"]["message"]:
        return rechazada("POL-06", "La reseña tiene texto: elegí otro motivo de cierre.")

    return permitida("POL-06", f"Cierre sin acción admitido. Motivo: {accion.motivo}.",
                     evidencia={"motivo": accion.motivo})