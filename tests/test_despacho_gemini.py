from types import SimpleNamespace
from unittest.mock import patch

from src.agente.despacho_gemini import preparar_despacho_gemini


def test_accion_rechazada_no_llega_al_despacho():
    # Simulamos dos propuestas y sus resultados de políticas.
    asociaciones = [
        {
            "indice": 0,
            "propuesta": {"accion": "draft_customer_reply"},
            "resultado": SimpleNamespace(
                decision="permitida",
                ruta="registrar",
            ),
        },
        {
            "indice": 1,
            "propuesta": {"accion": "flag_seller"},
            "resultado": SimpleNamespace(
                decision="rechazada",
                ruta="rechazar",
            ),
        },
    ]

    # Reemplazamos temporalmente la función que obtiene
    # las asociaciones por nuestros datos simulados.
    with patch(
        "src.agente.despacho_gemini.asociar_propuestas_resultados",
        return_value=asociaciones,
    ):
        resultado = preparar_despacho_gemini({})

    tareas = resultado["tareas_despacho"]

    # Solo debe prepararse la acción permitida.
    assert len(tareas) == 1
    assert tareas[0]["propuesta"]["accion"] == "draft_customer_reply"
    assert tareas[0]["estado"] == "pendiente_revision_humana"


def test_accion_no_permitida_no_llega_al_despacho():
    asociaciones = [
        {
            "indice": 0,
            "propuesta": {"accion": "issue_refund"},
            "resultado": SimpleNamespace(
                decision="requiere_revision",
                ruta="escalar",
            ),
        },
    ]

    with patch(
        "src.agente.despacho_gemini.asociar_propuestas_resultados",
        return_value=asociaciones,
    ):
        resultado = preparar_despacho_gemini({})

    # Ninguna tarea debe avanzar al despacho.
    assert resultado["tareas_despacho"] == []
