# El resultado de aplicar la política a una acción propuesta.

from typing import Literal

from pydantic import BaseModel


Decision = Literal["permitida", "requiere_aprobacion", "rechazada", "informacion_insuficiente"]
Ruta = Literal["registrar", "aprobar", "rechazar", "escalar"]


class Resultado(BaseModel):
    decision: Decision
    ruta: Ruta
    politica_id: str               # la regla aplicada, ej.: "POL-01.T1"
    motivo: str                    # si es un rechazo, es el mensaje que recibe el LLM
    evidencia: dict = {}           # los datos del contexto que sustentan la decisión
    monto_calculado: float | None = None


# --- Atajos para no repetir decision y ruta en cada regla ---

def permitida(politica_id: str, motivo: str, evidencia: dict | None = None) -> Resultado:
    return Resultado(decision="permitida", ruta="registrar",
                     politica_id=politica_id, motivo=motivo, evidencia=evidencia or {})


def requiere_aprobacion(politica_id: str, motivo: str, monto: float | None = None,
                        evidencia: dict | None = None) -> Resultado:
    return Resultado(decision="requiere_aprobacion", ruta="aprobar",
                     politica_id=politica_id, motivo=motivo, evidencia=evidencia or {},
                     monto_calculado=monto)


def rechazada(politica_id: str, motivo: str, escalar: bool = False,
              evidencia: dict | None = None) -> Resultado:
    # escalar=True: el rechazo no se corrige reintentando (contradicción, tope excedido).
    return Resultado(decision="rechazada", ruta="escalar" if escalar else "rechazar",
                     politica_id=politica_id, motivo=motivo, evidencia=evidencia or {})


def informacion_insuficiente(politica_id: str, motivo: str, evidencia: dict | None = None) -> Resultado:
    return Resultado(decision="informacion_insuficiente", ruta="escalar",
                     politica_id=politica_id, motivo=motivo, evidencia=evidencia or {})