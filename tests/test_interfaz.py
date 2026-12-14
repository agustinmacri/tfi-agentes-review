# Tests de las piezas de la interfaz que no dependen de Streamlit.

from langgraph.checkpoint.memory import InMemorySaver

from src.agente.hitl import crear_serializador
from src.agente.orquestador import crear_orquestador
from src.interfaz.grafo import COLOR_ACTIVO, COLOR_VISITADO, dot
from src.interfaz.navegacion import siguiente_caso
from src.interfaz.recorrido import describir_paso
from tests.test_orquestador import _analizador_que_agota_reintentos


def test_el_dibujo_resalta_el_nodo_activo_y_los_visitados():
    grafo = crear_orquestador().get_graph()

    texto = dot(grafo, activo="validar_politicas", visitados={"cargar_contexto"})

    assert f'"validar_politicas" [label="Validar políticas\\n(el código decide)", fillcolor="{COLOR_ACTIVO}"' in texto
    assert f'"cargar_contexto" [label="Cargar contexto\\n(datos del pedido)", fillcolor="{COLOR_VISITADO}"' in texto
    assert '"validar_politicas" -> "analizar_reclamo" [label=" reintentar", style=dashed]' in texto


def test_el_recorrido_cuenta_el_loop_de_reintentos():
    agente = crear_orquestador(funcion_analisis=_analizador_que_agota_reintentos,
                               checkpointer=InMemorySaver(serde=crear_serializador()))
    config = {"configurable": {"thread_id": "recorrido"}}
    agente.invoke({"id_resena": "00397dc753e8c52a2dd4d73a20b88ae7", "contexto_caso": None}, config)
    historia = list(reversed(list(agente.get_state_history(config))))
    pasos = [(nodo, despues.values) for antes, despues in zip(historia, historia[1:])
             for nodo in antes.next if nodo != "__start__"]

    lineas = [describir_paso(nodo, valores) for nodo, valores in pasos]

    assert [nodo for nodo, _ in pasos].count("analizar_reclamo") == 3
    assert lineas[0].startswith("Contexto al 2018-03-21")
    assert "✗ rechazada (POL-01.T1)" in lineas[2]
    assert lineas[-1] == "Se agotaron los intentos (3): el caso completo va a una persona."


CASOS = [("R1", "awaiting_approval"), ("R2", "awaiting_approval"), ("P1", "pending"), ("P2", "pending"), ("D1", "done")]


def test_siguiente_va_primero_a_lo_que_espera_revision():
    assert siguiente_caso("P1", CASOS) == "R1"
    assert siguiente_caso("D1", CASOS) == "R1"


def test_siguiente_recorre_en_orden_y_vuelve_al_principio():
    assert siguiente_caso("R1", CASOS) == "R2"
    assert siguiente_caso("R2", CASOS) == "P1"
    assert siguiente_caso("P2", [("P1", "pending"), ("P2", "pending")]) == "P1"


def test_siguiente_sin_nada_mas_devuelve_none():
    assert siguiente_caso("P1", [("P1", "pending"), ("D1", "done")]) is None



def test_un_caso_automatico_no_dice_que_espero_a_una_persona():
    automatica = {"ruta": "registrar", "estado": "pendiente",
                  "propuesta": {"accion": "draft_customer_reply", "datos": {}}}
    valores = {"tareas_despacho": [automatica]}

    assert describir_paso("revisar_tareas_humanas", valores) == "Nada para revisar: todo se resolvió sin pausa."
    assert describir_paso("registrar_decisiones", valores) == "Caso terminado."


def test_un_caso_con_algo_para_aprobar_espera_a_la_persona():
    para_aprobar = {"ruta": "aprobar", "estado": "pendiente", "indice": 0,
                    "propuesta": {"accion": "issue_refund", "datos": {}}}

    assert describir_paso("revisar_tareas_humanas", {"tareas_despacho": [para_aprobar]}) == "Esperando a quien revisa."


def test_los_nodos_salteados_se_dibujan_punteados():
    texto = dot(crear_orquestador().get_graph(), salteados={"cargar_contexto"})

    assert 'style="rounded,filled,dashed"' in texto
