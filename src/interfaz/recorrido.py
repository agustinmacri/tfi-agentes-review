# Describe en una línea qué hizo el agente en cada paso, a partir del estado después del paso.

from src.agente.hitl import obtener_tareas_humanas

ACCIONES = {
    "issue_refund": "reembolso",
    "reship_items": "reenvío",
    "flag_seller": "señalar vendedor",
    "draft_customer_reply": "respuesta al cliente",
    "escalate_to_human": "escalar a una persona",
    "close_without_action": "cerrar sin acción",
}

RUTAS = {
    "registrar": "✓ automática",
    "aprobar": "⏸ requiere aprobación",
    "escalar": "⚠ escala",
    "rechazar": "✗ rechazada",
}


def _accion(propuesta):
    return ACCIONES.get(propuesta["accion"], propuesta["accion"])


def describir_paso(nodo, valores):
    if nodo == "cargar_contexto":
        contexto = valores.get("contexto_caso")
        if not contexto:
            return "La reseña no existe."
        return f"Contexto al {str(contexto['as_of'])[:10]}: {len(contexto['orders'])} pedido(s), {len(contexto['sellers'])} vendedor(es)."
    if nodo == "analizar_reclamo":
        propuestas = valores.get("propuestas", [])
        if not propuestas:
            return "Gemini no propuso acciones."
        return "Gemini propone: " + ", ".join(_accion(p) for p in propuestas) + "."
    if nodo == "validar_politicas":
        partes = [
            f"{_accion(p)} {RUTAS.get(r.ruta, r.ruta)} ({r.politica_id})"
            for p, r in zip(valores.get("propuestas", []), valores.get("resultados_validacion", []))
        ]
        return "Política: " + "; ".join(partes) + "."
    if nodo == "preparar_despacho":
        return f"{len(valores.get('tareas_despacho', []))} tarea(s) listas."
    if nodo == "escalar_caso":
        return f"Se agotaron los intentos ({valores.get('intentos')}): el caso completo va a una persona."
    if nodo == "registrar_propuestas":
        return "Propuestas guardadas en app.actions."
    if nodo == "revisar_tareas_humanas":
        if not paso_por_una_persona(valores):
            return "Nada para revisar: todo se resolvió sin pausa."
        decisiones = valores.get("decisiones_humanas")
        if not decisiones:
            return "Esperando a quien revisa."
        return "Decidió: " + ", ".join(d["decision"] for d in decisiones) + "."
    if nodo == "registrar_decisiones":
        if not paso_por_una_persona(valores):
            return "Caso terminado."
        return "Decisiones guardadas; caso terminado."
    return nodo


def paso_por_una_persona(valores):
    """El nodo de revisión corre siempre, pero solo pausa si hay tareas para una persona."""
    return bool(obtener_tareas_humanas(valores.get("tareas_despacho", [])))
