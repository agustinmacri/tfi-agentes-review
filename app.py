# Interfaz del agente de reclamos: cola de casos, el caso, el grafo del agente y la revisión humana.
# Correr con: streamlit run app.py

import time
from datetime import date

import streamlit as st

from src import cola
from src.context import get_case_context
from src.database.connection import get_connection
from src.interfaz.grafo import dot
from src.interfaz.recorrido import ACCIONES, describir_paso


st.set_page_config(page_title="Reclamos Olist", page_icon="📦", layout="wide")

ICONOS = {
    "awaiting_approval": "⏸",
    "pending": "🕓",
    "in_progress": "⚙",
    "failed": "❌",
    "done": "✅",
    "escalated": "⚠",
}
ESTADOS = {
    "awaiting_approval": "para revisar",
    "pending": "en cola",
    "in_progress": "en curso",
    "failed": "falló",
    "done": "terminado",
    "escalated": "escalado",
}
ORDEN_ESTADOS = ["awaiting_approval", "pending", "failed", "in_progress", "done", "escalated"]
DECISIONES = {
    "aprobar": "Aprobar",
    "rechazar": "Rechazar",
    "modificar": "Modificar",
}


# --- Recursos que viven mientras corre la app ---

@st.cache_resource
def _agente_abierto():
    # Se guarda también el gestor: si se pierde la referencia, Python lo cierra y con él la conexión
    # del checkpointer ("the connection is closed").
    gestor = cola.abrir_agente()
    return gestor, gestor.__enter__()


def agente():
    return _agente_abierto()[1]


@st.cache_resource
def grafo():
    return agente().get_graph()


def consultar(sql, parametros=()):
    with get_connection() as conexion:
        return conexion.execute(sql, parametros).fetchall()


def ejecutar(funcion, *argumentos):
    with get_connection() as conexion:
        return funcion(conexion, *argumentos)


# --- Barra lateral: el reloj y la cola ---

def barra_lateral():
    st.sidebar.title("📦 Reclamos Olist")

    fecha = ejecutar(cola.fecha_simulada)
    st.sidebar.metric("Fecha simulada", fecha.strftime("%d/%m/%Y") if fecha else "sin empezar")
    with st.sidebar.expander("Mover el reloj"):
        inicio = st.date_input("Empezar después de", value=date(2018, 3, 1),
                               min_value=date(2016, 9, 1), max_value=date(2018, 9, 1))
        if st.button("Fijar fecha"):
            ejecutar(cola.fijar_fecha, inicio)
            st.rerun()
    if st.sidebar.button("📅 Simular día siguiente", width="stretch"):
        dia, nuevos = ejecutar(cola.simular_dia)
        st.toast(f"{dia:%d/%m/%Y}: {nuevos} caso(s) nuevo(s)")

    conteos = dict(consultar("SELECT status, count(*) FROM app.cases GROUP BY 1"))
    st.sidebar.caption(" · ".join(f"{ICONOS[e]} {conteos[e]} {ESTADOS[e]}" for e in ORDEN_ESTADOS if e in conteos)
                       or "La cola está vacía.")

    st.sidebar.text_input("Quién revisa", key="revisor", value="revisor")
    st.sidebar.slider("Pausa entre pasos (s)", 0.0, 2.0, 0.6, 0.1, key="pausa",
                      help="Para seguir el grafo con la vista; 0 = lo más rápido posible.")

    casos = consultar(
        """
        SELECT review_id, status FROM app.cases
        ORDER BY array_position(%s, status), case_id
        LIMIT 200
        """,
        (ORDEN_ESTADOS,),
    )
    if not casos:
        st.sidebar.info("Simulá un día para cargar casos.")
        return None
    opciones = [review_id for review_id, _ in casos]
    estados = dict(casos)
    return st.sidebar.radio(
        "Casos",
        opciones,
        format_func=lambda review_id: f"{ICONOS[estados[review_id]]} {review_id[:8]} · {ESTADOS[estados[review_id]]}",
        key="caso",
    )


# --- El caso: lo que ve el agente ---

def mostrar_contexto(contexto):
    resena = contexto["review"]
    st.markdown(f"#### {'★' * resena['score']}{'☆' * (5 - resena['score'])}")
    if resena.get("title"):
        st.markdown(f"**{resena['title']}**")
    st.markdown(f"> {resena.get('message') or '_(sin texto)_'}")
    st.caption(f"Fecha de la reseña: {contexto['as_of']:%d/%m/%Y}. El agente ve los datos a esa fecha.")

    for pedido in contexto["orders"]:
        entregado = pedido.get("delivered_date")
        estimado = pedido.get("estimated_delivery_date")
        if entregado:
            entrega = f"entregado el {entregado:%d/%m}"
        elif estimado and estimado < contexto["as_of"]:
            entrega = f"**sin entregar, {(contexto['as_of'] - estimado).days} día(s) de atraso**"
        else:
            entrega = "sin entregar, todavía en plazo"
        st.markdown(f"**Pedido** `{pedido['order_id'][:8]}` · {pedido['order_status']} · {entrega}")
        filas = [
            {"ítem": item["order_item_id"], "categoría": item.get("category"), "precio": item["price"],
             "flete": item["freight_value"]}
            for item in pedido["items"]
        ]
        if filas:
            st.dataframe(filas, hide_index=True, width="stretch")
        total = pedido["payments"]["total"]
        st.caption(f"Pagado: R$ {total}" if total is not None else "Sin pago registrado")

    for vendedor in contexto["sellers"]:
        tasa, plataforma = vendedor.get("seller_late_rate"), vendedor.get("platform_late_rate")
        muestra = vendedor["delivered_orders"] + vendedor["overdue_orders"]
        texto = f"atraso {tasa:.1%} vs {plataforma:.1%} de la plataforma" if tasa is not None else "pocos datos"
        st.caption(f"Vendedor `{vendedor['seller_id'][:8]}`: {texto} (muestra {muestra})")


# --- El agente: el grafo en vivo o el recorrido guardado ---

def correr_en_vivo(lugar, funcion):
    """Corre la función del agente mostrando el grafo nodo a nodo."""
    visitados = []

    def al_avanzar(nodo):
        lugar.graphviz_chart(dot(grafo(), activo=nodo, visitados=set(visitados)))
        visitados.append(nodo)
        time.sleep(st.session_state.get("pausa", 0))

    return funcion(al_avanzar)


def mostrar_recorrido(review_id):
    pasos = cola.recorrido_del_caso(agente(), review_id)
    if not pasos:
        st.graphviz_chart(dot(grafo()))
        return
    paso = st.slider("Paso", 1, len(pasos), len(pasos), key=f"paso:{review_id}") if len(pasos) > 1 else 1
    nodos = [nodo for nodo, _ in pasos]
    st.graphviz_chart(dot(grafo(), activo=nodos[paso - 1], visitados=set(nodos[:paso - 1])))
    for numero, (nodo, valores) in enumerate(pasos[:paso], start=1):
        linea = f"{numero}. {describir_paso(nodo, valores)}"
        st.markdown(f"**{linea}**" if numero == paso else linea)


# --- La revisión humana ---

def _campo(tarea, campo, clave, contexto):
    datos = tarea["propuesta"]["datos"]
    if campo == "tipo_reembolso":
        opciones = ["total", "parcial"]
        return st.selectbox("Tipo de reembolso", opciones, index=opciones.index(datos.get(campo, "parcial")), key=clave)
    if campo == "item_ids":
        pedido = next((p for p in contexto["orders"] if p["order_id"] == datos.get("order_id")), None)
        ids = [item["order_item_id"] for item in pedido["items"]] if pedido else datos.get(campo, [])
        return st.multiselect("Ítems", ids, default=[i for i in datos.get(campo, []) if i in ids], key=clave)
    if campo == "metrica":
        opciones = ["atraso", "resenas_malas"]
        return st.selectbox("Métrica", opciones, index=opciones.index(datos.get(campo, "atraso")), key=clave)
    if campo == "texto_respuesta":
        return st.text_area("Texto (en portugués)", value=datos.get(campo, ""), key=clave)
    return st.text_input(campo, value=str(datos.get(campo, "")), key=clave)


def mostrar_tarea(tarea, hilo, contexto):
    """Una tarea de la hoja y los controles para decidirla. Devuelve la decisión armada."""
    posicion = tarea["posicion"]
    prefijo = f"{hilo}:{posicion}"
    with st.container(border=True):
        if "propuesta" in tarea and tarea["propuesta"]:
            propuesta = tarea["propuesta"]
            titulo = ACCIONES.get(propuesta["accion"], propuesta["accion"]).capitalize()
            monto = f" · R$ {tarea['monto_calculado']}" if tarea.get("monto_calculado") is not None else ""
            st.markdown(f"**{posicion + 1}. {titulo}**{monto}")
            st.caption(f"{tarea.get('politica_id')}: {tarea.get('motivo')}")
            datos = propuesta["datos"]
            if datos.get("texto_respuesta"):
                st.markdown(f"> {datos['texto_respuesta']}")
            st.markdown(f"_{datos.get('justificacion', '')}_")
            detalles = {k: v for k, v in datos.items() if k not in ("justificacion", "texto_respuesta", "tipo_reclamo")}
            if detalles:
                st.json(detalles, expanded=False)
        else:
            st.markdown(f"**{posicion + 1}. Caso completo escalado** · {tarea.get('motivo_escalamiento')}")
            st.caption("El agente no llegó a una propuesta que cumpla la política. Intentos rechazados:")
            for rechazo in tarea.get("rechazos_previos", []):
                st.markdown(f"- intento {rechazo['intento']}: {rechazo['accion']} → {rechazo['politica_id']}: {rechazo['motivo']}")

        posibles = tarea["decisiones_posibles"]
        decision = st.radio("Decisión", posibles, format_func=DECISIONES.get, horizontal=True, key=f"{prefijo}:decision")
        armada = {"posicion": posicion, "decision": decision}
        if decision == "rechazar":
            por_fuera = st.checkbox("Lo resuelvo por fuera del sistema", key=f"{prefijo}:por_fuera")
            comentario = st.text_input("Comentario" + (" (obligatorio)" if por_fuera else " (opcional)"),
                                       key=f"{prefijo}:comentario_rechazo")
            if por_fuera:
                armada["resuelto_por_fuera"] = True
            if comentario.strip():
                armada["comentario"] = comentario
        elif decision == "modificar":
            armada["cambios"] = {
                campo: _campo(tarea, campo, f"{prefijo}:{campo}", contexto)
                for campo in tarea.get("campos_modificables", [])
            }
            armada["comentario"] = st.text_input("Por qué lo cambiás (obligatorio)", key=f"{prefijo}:comentario")
        return armada


def mostrar_revision(review_id, estado, lugar_grafo):
    hoja = estado.interrupts[0].value
    hilo = ejecutar(cola.hilo_del_caso, review_id)
    st.subheader("Revisión")
    if hoja.get("error"):
        st.error(hoja["error"])
    decisiones = [mostrar_tarea(tarea, hilo, estado.values["contexto_caso"]) for tarea in hoja["tareas_humanas"]]
    if st.button("Confirmar decisiones", type="primary", width="stretch"):
        respuesta = {"decisiones": decisiones, "revisor": st.session_state.get("revisor", "revisor")}
        correr_en_vivo(lugar_grafo, lambda al_avanzar: cola.reanudar_caso(agente(), review_id, respuesta, al_avanzar))
        st.rerun()


def mostrar_acciones_guardadas(review_id):
    filas = consultar(
        """
        SELECT a.indice, a.action_type, a.status, a.politica_id, a.monto, a.decided_by, a.comentario,
               a.resuelto_por_fuera, a.final_params
        FROM app.actions a JOIN app.cases c USING (case_id)
        WHERE c.review_id = %s AND a.decided_by IS DISTINCT FROM 'reproceso'
        ORDER BY a.indice
        """,
        (review_id,),
    )
    st.subheader("Lo que quedó registrado")
    if not filas:
        st.caption("Sin acciones.")
        return
    st.dataframe(
        [
            {"acción": tipo, "estado": estado, "política": politica, "monto": monto, "decidió": quien,
             "comentario": comentario, "por fuera": por_fuera, "cambios": final}
            for _, tipo, estado, politica, monto, quien, comentario, por_fuera, final in filas
        ],
        hide_index=True,
        width="stretch",
    )


# --- Pantalla principal ---

def pantalla(review_id):
    estado_cola, resumen = consultar(
        "SELECT status, agent_summary FROM app.cases WHERE review_id = %s", (review_id,)
    )[0]
    st.markdown(f"### Caso `{review_id[:8]}` · {ICONOS[estado_cola]} {ESTADOS[estado_cola]}")

    estado = cola.estado_del_caso(agente(), review_id)
    contexto = estado.values.get("contexto_caso") if estado else None
    if contexto is None:
        contexto = get_case_context(review_id)

    col_caso, col_agente, col_revision = st.columns([1.1, 1.2, 1.3], gap="large")
    with col_caso:
        st.subheader("El reclamo")
        mostrar_contexto(contexto)

    with col_agente:
        st.subheader("El agente")
        lugar_grafo = st.empty()
        if estado_cola == "pending":
            if st.button("▶ Procesar este caso", type="primary", width="stretch"):
                if ejecutar(cola.tomar_caso, review_id):
                    try:
                        correr_en_vivo(lugar_grafo, lambda al_avanzar: cola.procesar_caso(
                            agente(), review_id, al_avanzar=al_avanzar))
                    except Exception as error:
                        st.error(f"El agente falló: {type(error).__name__}: {error}")
                        st.stop()
                st.rerun()
            lugar_grafo.graphviz_chart(dot(grafo()))
        else:
            with lugar_grafo.container():
                mostrar_recorrido(review_id)
        if estado_cola in ("failed", "in_progress"):
            st.warning(resumen or "El caso quedó a mitad de camino.")
            if st.button("Volver a la cola", width="stretch"):
                ejecutar(cola.reencolar, review_id)
                st.rerun()

    with col_revision:
        if estado is not None and estado.interrupts:
            mostrar_revision(review_id, estado, lugar_grafo)
        elif estado_cola in ("done", "awaiting_approval"):
            mostrar_acciones_guardadas(review_id)
        else:
            st.subheader("Revisión")
            st.caption("Cuando el agente termine, acá aparecen sus propuestas.")


caso = barra_lateral()
if caso:
    pantalla(caso)
else:
    st.title("Reclamos Olist")
    st.write("Cargá casos con **Simular día siguiente** en la barra lateral.")
