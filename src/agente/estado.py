

from typing import TypedDict, Any, NotRequired

from src.politicas.resultado import Resultado


class EstadoAgente(TypedDict):
    id_resena: str
    contexto_caso: dict[str, Any] | None
    accion_propuesta: str | None
    resultado_validacion: bool | None

    propuestas: NotRequired[list[dict[str, Any]]]
    resultados_validacion: NotRequired[list[Resultado]]
    tareas_despacho: NotRequired[list[dict[str, Any]]]
