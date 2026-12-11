from unittest.mock import patch, Mock, MagicMock

import httpx2
import pytest
from langgraph.errors import GraphInterrupt

from src.agente.nodo_gemini import analizar_reclamo_con_gemini
from src.tools.acciones import ACCIONES
from src.agente.observabilidad import (
    instrumentar_nodo,
    observabilidad_activa,
    registrar_consumo,
    enviar_trazas,
)


def test_timeout_gemini_escala_a_humano():

    estado = {
        "contexto_caso": {},
        "rechazos_previos": [],
    }

    with patch(
        "src.agente.nodo_gemini.generar_propuestas",
        side_effect=httpx2.ReadTimeout("Timeout simulado"),
    ) as mock_gemini:
        resultado = analizar_reclamo_con_gemini(estado)

    propuestas = resultado["propuestas"]

    assert len(propuestas) == 1
    assert propuestas[0]["accion"] == "escalate_to_human"

    ACCIONES["escalate_to_human"].model_validate(propuestas[0]["datos"])

    mock_gemini.assert_called_once()


def test_observabilidad_desactivada(monkeypatch):

    monkeypatch.setenv("LANGFUSE_ENABLED", "false")

    assert observabilidad_activa() is False

    with patch("src.agente.observabilidad.get_client") as cliente:
        nodo = instrumentar_nodo(
            "prueba",
            lambda estado: {"status": "ok"},
        )

        assert nodo({}) == {"status": "ok"}

        cliente.assert_not_called()


def test_falla_langfuse_no_interrumpe_nodo():

    funcion = Mock(return_value={"status": "ok"})

    with (
        patch(
            "src.agente.observabilidad.observabilidad_activa",
            return_value=True,
        ),
        patch(
            "src.agente.observabilidad.get_client",
            side_effect=RuntimeError("Falla simulada"),
        ),
    ):
        nodo = instrumentar_nodo("prueba", funcion)

        assert nodo({}) == {"status": "ok"}

    funcion.assert_called_once_with({})


def test_error_del_nodo_no_se_oculta():

    funcion = Mock(side_effect=ValueError("Error del agente"))

    with patch(
        "src.agente.observabilidad.observabilidad_activa",
        return_value=False,
    ):
        nodo = instrumentar_nodo("prueba", funcion)

        with pytest.raises(ValueError, match="Error del agente"):
            nodo({})

    funcion.assert_called_once_with({})


def test_falla_registro_tokens_no_interrumpe():

    generacion = Mock()
    generacion.update.side_effect = RuntimeError("Falla simulada")

    respuesta = Mock()
    respuesta.usage_metadata.prompt_token_count = 100
    respuesta.usage_metadata.candidates_token_count = 50
    respuesta.usage_metadata.total_token_count = 150

    registrar_consumo(generacion, respuesta)

    generacion.update.assert_called_once()


def test_falla_exportacion_no_interrumpe():

    cliente = Mock()
    cliente.flush.side_effect = RuntimeError("Falla simulada")

    with (
        patch(
            "src.agente.observabilidad.observabilidad_activa",
            return_value=True,
        ),
        patch(
            "src.agente.observabilidad.get_client",
            return_value=cliente,
        ),
    ):
        enviar_trazas()

    cliente.flush.assert_called_once()


def test_pausa_de_revision_humana_no_es_error():

    cliente = MagicMock()
    gestor = cliente.start_as_current_observation.return_value
    observacion = gestor.__enter__.return_value

    pausa = GraphInterrupt("hoja de revisión con order_id y justificación")
    funcion = Mock(side_effect=pausa)

    with (
        patch(
            "src.agente.observabilidad.observabilidad_activa",
            return_value=True,
        ),
        patch(
            "src.agente.observabilidad.get_client",
            return_value=cliente,
        ),
    ):
        nodo = instrumentar_nodo("revisar_tareas_humanas", funcion)

        with pytest.raises(GraphInterrupt):
            nodo({})

    # El span se cierra sin la excepción: ni ERROR ni contenido del caso.
    gestor.__exit__.assert_called_once_with(None, None, None)
    observacion.update.assert_called_once_with(
        metadata={"pausa_revision_humana": True}
    )


def test_el_nodo_de_gemini_informa_el_modelo_y_la_version_del_prompt(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-de-prueba")
    estado = {"contexto_caso": {}, "rechazos_previos": []}

    with patch("src.agente.nodo_gemini.generar_propuestas", return_value=[]):
        resultado = analizar_reclamo_con_gemini(estado)

    assert resultado["modelo"] == "gemini-de-prueba"
    assert len(resultado["version_prompt"]) == 8


def test_la_version_del_prompt_cambia_si_cambia_la_skill(monkeypatch):
    from src.agente import gemini

    antes = gemini.version_prompt()
    monkeypatch.setattr(gemini, "instrucciones_del_agente", lambda: "otro texto")

    assert gemini.version_prompt() != antes
