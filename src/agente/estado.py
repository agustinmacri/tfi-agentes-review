

from typing import TypedDict, Any, NotRequired, Annotated, Literal
import operator
from src.politicas.resultado import Resultado



class Rechazo(TypedDict):
    intento: int
    accion: str
    politica_id: str
    motivo: str


class EstadoAgente(TypedDict):
    id_resena: str
    contexto_caso: dict[str, Any] | None
    accion_propuesta: str | None
    resultado_validacion: bool | None

    propuestas: NotRequired[list[dict[str, Any]]]
    resultados_validacion: NotRequired[list[Resultado]]
    tareas_despacho: NotRequired[list[dict[str, Any]]]

    intentos: NotRequired[int]
    rechazos_previos: NotRequired[Annotated[list[Rechazo], operator.add]]
    stop_reason: NotRequired[Literal["final", "max_reintentos", "sin_propuestas"]]
