# Dibuja el grafo del agente (formato DOT de Graphviz) con el nodo activo resaltado.

NOMBRES = {
    "__start__": "inicio",
    "__end__": "fin",
    "cargar_contexto": "Cargar contexto\n(datos del pedido)",
    "analizar_reclamo": "Analizar reclamo\n(Gemini propone)",
    "validar_politicas": "Validar políticas\n(el código decide)",
    "preparar_despacho": "Preparar despacho",
    "escalar_caso": "Escalar el caso",
    "registrar_propuestas": "Guardar propuestas",
    "revisar_tareas_humanas": "Revisión humana ⏸",
    "registrar_decisiones": "Guardar decisiones",
}

COLOR_ACTIVO = "#f5a623"
COLOR_VISITADO = "#b7dcb7"
COLOR_NORMAL = "#eeeeee"


def _id(nodo):
    return '"' + nodo.replace('"', "") + '"'


def dot(grafo, activo=None, visitados=()):
    """grafo: agente.get_graph(). activo: el nodo que se está ejecutando. visitados: los que ya corrieron."""
    lineas = [
        "digraph {",
        '  bgcolor="transparent"; rankdir=TB; nodesep=0.4; ranksep=0.35;',
        '  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, color="#888888"];',
        '  edge [color="#888888", fontname="Helvetica", fontsize=9, fontcolor="#888888"];',
    ]
    for nodo in grafo.nodes:
        if nodo in ("__start__", "__end__"):
            lineas.append(f'  {_id(nodo)} [label="{NOMBRES[nodo]}", shape=oval, fillcolor="{COLOR_NORMAL}"];')
            continue
        color = COLOR_ACTIVO if nodo == activo else COLOR_VISITADO if nodo in visitados else COLOR_NORMAL
        ancho = 3 if nodo == activo else 1
        etiqueta = NOMBRES.get(nodo, nodo).replace("\n", "\\n")
        lineas.append(f'  {_id(nodo)} [label="{etiqueta}", fillcolor="{color}", penwidth={ancho}];')
    for flecha in grafo.edges:
        atributos = f'label=" {flecha.data}", style=dashed' if flecha.conditional and flecha.data else ""
        lineas.append(f"  {_id(flecha.source)} -> {_id(flecha.target)} [{atributos}];")
    lineas.append("}")
    return "\n".join(lineas)
