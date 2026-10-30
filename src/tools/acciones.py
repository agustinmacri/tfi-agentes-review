# Las 6 acciones del agente (versión 0.2 de la política).
# Cada clase es la "ficha" de una acción: qué datos tiene que completar el LLM para proponerla.
# Ninguna ejecuta nada: el código valida la propuesta y la guarda en app.actions.

from typing import Literal

from pydantic import BaseModel, Field

from src.politicas.parametros import LARGO_MAX_RESPUESTA


# --- Listas cerradas de valores (las mismas del documento de políticas) ---

TipoReclamo = Literal[
    "no_recibido",
    "demora",
    "faltan_items",
    "danado",
    "producto_incorrecto",
    "calidad",
    "sin_reclamo",
    "otro",
]

MotivoEscalamiento = Literal[
    "amenaza_legal",
    "contradiccion_datos",
    "informacion_insuficiente",
    "excede_tope",
    "multiples_vendedores",
    "reclamo_ambiguo",
    "reintentos_agotados",
    "otro",
]

MotivoCierre = Literal[
    "sin_reclamo",
    "reclamo_no_accionable",
    "ya_atendido",
    "sin_texto_sin_incidencia",
]


# --- Lo que tienen en común las 6 acciones ---

class AccionBase(BaseModel):
    tipo_reclamo: TipoReclamo = Field(
        description="Qué reclama el cliente según el texto de la reseña."
    )
    amenaza_legal: bool = Field(
        description="True si el cliente amenaza con acciones legales (ej.: 'vou processar', 'Procon')."
    )
    justificacion: str = Field(
        min_length=20,
        description="Por qué propone esta acción, citando datos del contexto (fechas, ítems, tasas).",
    )


# --- Las 6 acciones ---

class IssueRefund(AccionBase):
    """Propone un reembolso. No paga nada: queda pendiente de aprobación humana.
    El monto lo calcula el sistema, no el LLM."""

    order_id: str = Field(description="Pedido a reembolsar. Tiene que ser uno de los pedidos del contexto.")
    tipo_reembolso: Literal["total", "parcial"] = Field(
        description="total: pedido no recibido o anulado. parcial: faltan ítems o llegaron dañados o incorrectos."
    )
    item_ids: list[int] = Field(
        default_factory=list,
        description="order_item_id de los ítems afectados. Obligatorio si es parcial; vacío si es total.",
    )


class ReshipItems(AccionBase):
    """Propone reenviar ítems dañados, incorrectos, faltantes o perdidos.
    Queda pendiente de aprobación humana y de verificación de stock."""

    order_id: str = Field(description="Pedido al que pertenecen los ítems.")
    item_ids: list[int] = Field(
        min_length=1,
        description="order_item_id de los ítems a reenviar. Al menos uno.",
    )


class FlagSeller(AccionBase):
    """Propone señalar a un vendedor por un patrón de problemas.
    Es una alerta interna para revisión humana, no una sanción."""

    seller_id: str = Field(description="Vendedor a señalar. Tiene que estar en los vendedores del contexto.")
    metrica: Literal["atraso", "resenas_malas"] = Field(
        description="Qué tasa del vendedor muestra el patrón comparada con la plataforma."
    )


class DraftCustomerReply(AccionBase):
    """Redacta una respuesta para el cliente. No se envía: la revisa una persona."""

    texto_respuesta: str = Field(
        min_length=1,
        max_length=LARGO_MAX_RESPUESTA,
        description="Respuesta en portugués. No promete reembolsos ni reenvíos que no se hayan propuesto; "
                    "si se propusieron, los presenta como 'em análise'. No incluye montos ni fechas.",
    )


class EscalateToHuman(AccionBase):
    """Deriva el caso completo a una persona."""

    motivo: MotivoEscalamiento = Field(description="Por qué el caso necesita a una persona.")
    pendiente_de_verificar: str = Field(
        min_length=10,
        description="Qué tiene que revisar la persona y qué datos faltan.",
    )


class CloseWithoutAction(AccionBase):
    """Cierra el caso sin acción, dejando registrado el motivo."""

    motivo: MotivoCierre = Field(description="Por qué no corresponde ninguna acción.")


# --- Catálogo: nombre de la herramienta → su ficha ---

ACCIONES = {
    "issue_refund": IssueRefund,
    "reship_items": ReshipItems,
    "flag_seller": FlagSeller,
    "draft_customer_reply": DraftCustomerReply,
    "escalate_to_human": EscalateToHuman,
    "close_without_action": CloseWithoutAction,
}