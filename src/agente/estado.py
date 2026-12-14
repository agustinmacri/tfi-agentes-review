

from typing import TypedDict, Any, NotRequired, Annotated, Literal
import operator
from src.politicas.resultado import Resultado, Ruta



class Rechazo(TypedDict):
    intento: int
    accion: str
    politica_id: str
    motivo: str

class Tarea(TypedDict):
    ruta: Ruta
    estado: str
    # Tarea por propuesta (preparar_despacho)
    indice: NotRequired[int]
    propuesta: NotRequired[dict[str, Any]]
    resultado: NotRequired[Resultado]
    # Tarea del caso completo (escalar_caso)
    propuestas: NotRequired[list[dict[str, Any]]]
    resultados: NotRequired[list[Resultado]]
    motivo: NotRequired[str]
    rechazos_previos: NotRequired[list[Rechazo]]
    # Si la persona la modificó (hitl.py): la propuesta y el resultado de antes, y por qué.
    propuesta_original: NotRequired[dict[str, Any]]
    resultado_original: NotRequired[Resultado]
    comentario_humano: NotRequired[str]
    resuelto_por_fuera: NotRequired[bool]


class EstadoAgente(TypedDict):
    id_resena: str
    contexto_caso: dict[str, Any] | None

    propuestas: NotRequired[list[dict[str, Any]]]
    resultados_validacion: NotRequired[list[Resultado]]
    tareas_despacho:  NotRequired[list[Tarea]]

    intentos: NotRequired[int]
    rechazos_previos: NotRequired[Annotated[list[Rechazo], operator.add]]
    stop_reason: NotRequired[Literal["final", "max_reintentos", "sin_propuestas"]]
    modelo: NotRequired[str]
    version_prompt: NotRequired[str]
    # {"posicion", "decision"}; "modificar" suma "cambios" y "comentario"; "rechazar" puede sumar
    # "resuelto_por_fuera" y "comentario".
    decisiones_humanas: NotRequired[list[dict[str, Any]]]
    revisor: NotRequired[str]
