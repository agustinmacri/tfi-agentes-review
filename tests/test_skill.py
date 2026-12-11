# Tests de la skill verificar-reclamo y su cargador. No necesitan la base ni Gemini.

import json
import re
from typing import get_args

import pytest

from src.politicas import parametros
from src.politicas.sin_costo import evaluar_respuesta
from src.skills import cargador
from src.skills.cargador import CARPETA_SKILLS, cargar_skill, completar_huecos, leer_encabezado
from src.tools.acciones import ACCIONES, DraftCustomerReply, MotivoCierre, MotivoEscalamiento, TipoReclamo
from src.agente.gemini import FORMATO_RESPUESTA, instrucciones_del_agente


SKILL = "verificar-reclamo"
CARPETA = CARPETA_SKILLS / SKILL


@pytest.fixture(autouse=True)
def limpiar_cache():
    # cargar_skill guarda el resultado; cada test arranca de cero.
    cargar_skill.cache_clear()
    yield
    cargar_skill.cache_clear()


# --- La carpeta ---

def test_el_encabezado_tiene_nombre_descripcion_y_recursos_existentes():
    encabezado, cuerpo = leer_encabezado((CARPETA / "SKILL.md").read_text(encoding="utf-8"))
    assert encabezado["name"] == SKILL
    assert len(encabezado["description"]) > 50
    assert encabezado["recursos"], "La skill tiene que listar sus recursos."
    for recurso in encabezado["recursos"]:
        assert (CARPETA / recurso).exists(), f"Falta el recurso {recurso}"
    assert cuerpo.startswith("# Skill")


def test_skill_inexistente_da_error():
    with pytest.raises(FileNotFoundError):
        cargar_skill("no-existe")


# --- Los huecos se completan desde el código ---

def test_no_quedan_huecos_sin_completar():
    assert "{{" not in cargar_skill(SKILL)


def test_un_hueco_sin_valor_es_un_error():
    with pytest.raises(ValueError, match="NO_EXISTE"):
        completar_huecos("hola {{NO_EXISTE}}", {})


def test_los_numeros_salen_de_parametros():
    texto = cargar_skill(SKILL)
    assert f"{parametros.DIAS_ATRASO_REEMBOLSO} días o más" in texto
    assert f"R$ {int(parametros.TOPE_REEMBOLSO)}" in texto
    assert f"{parametros.MIN_MUESTRA_FLAG} datos o más" in texto


def test_si_cambia_un_parametro_cambia_la_skill(monkeypatch):
    original = parametros.DIAS_ATRASO_REEMBOLSO
    monkeypatch.setattr(parametros, "DIAS_ATRASO_REEMBOLSO", original + 3)
    texto = cargar_skill(SKILL)
    assert f"{original + 3} días o más" in texto
    assert f"{original} días o más" not in texto


# --- La skill cubre todo lo que define el código ---

def test_menciona_todas_las_acciones():
    texto = cargar_skill(SKILL)
    for nombre in ACCIONES:
        assert f"### {nombre}" in texto, f"Falta la ficha de {nombre}"


def test_menciona_todos_los_valores_de_los_catalogos():
    texto = cargar_skill(SKILL)
    for catalogo in (TipoReclamo, MotivoEscalamiento, MotivoCierre):
        for valor in get_args(catalogo):
            assert f"`{valor}`" in texto, f"Falta el valor {valor}"


def test_las_fichas_incluyen_las_descripciones_de_los_campos():
    texto = cargar_skill(SKILL)
    for modelo in ACCIONES.values():
        for campo in modelo.model_fields.values():
            assert campo.description in texto


# --- Los ejemplos siguen siendo correctos con la política actual ---

def _secciones_de_ejemplos():
    texto = (CARPETA / "ejemplos.md").read_text(encoding="utf-8")
    return texto.split("\n## Ejemplo ")[1:]


def test_el_ejemplo_real_es_coherente_con_los_parametros():
    # Ejemplo 1 (reseña 045c07d0): 2 días de atraso, muestra 162, tasa 0,309 contra 0,093.
    # Si cambia un parámetro y el razonamiento del ejemplo deja de valer, hay que actualizarlo.
    assert 2 < parametros.DIAS_ATRASO_REEMBOLSO, "Con este parámetro el ejemplo 1 ya admitiría reembolso"
    assert 162 >= parametros.MIN_MUESTRA_FLAG, "Con este parámetro el vendedor del ejemplo 1 no alcanza la muestra"
    assert 0.309 >= parametros.MULTIPLO_TASA_FLAG * 0.093, "Con este parámetro no hay patrón en el ejemplo 1"


def test_los_valores_usados_en_los_ejemplos_existen():
    texto = (CARPETA / "ejemplos.md").read_text(encoding="utf-8")
    for valor in re.findall(r"tipo_reclamo=(\w+)", texto):
        assert valor in get_args(TipoReclamo)
    for accion in re.findall(r"^- `(\w+)\(", texto, flags=re.MULTILINE):
        assert accion in ACCIONES


def test_las_respuestas_de_los_ejemplos_cumplen_la_politica():
    patron = re.compile(r'draft_customer_reply\(tipo_reclamo=(\w+), texto_respuesta="([^"]+)"\)')
    revisadas = 0
    for seccion in _secciones_de_ejemplos():
        # Solo cuentan las acciones finales del ejemplo, no las del intento rechazado.
        final = seccion.split("**Segundo intento:**")[-1].split("**Acciones:**")[-1]
        acciones_del_caso = set(re.findall(r"`(\w+)\(", final))
        for tipo, texto in patron.findall(final):
            respuesta = DraftCustomerReply(tipo_reclamo=tipo, texto_respuesta=texto,
                                           justificacion="Respuesta del ejemplo de la skill.")
            resultado = evaluar_respuesta(respuesta, {}, acciones_del_caso)
            assert resultado.decision == "permitida", f"{texto!r}: {resultado.motivo}"
            revisadas += 1
    assert revisadas >= 3


def test_los_ejemplos_no_usan_casos_del_benchmark():
    # Un caso de evaluación en el prompt le da la respuesta a Gemini y anula la medición.
    casos = json.loads((CARPETA_SKILLS.parents[1] / "benchmark" / "cases.json").read_text(encoding="utf-8"))
    texto = "".join(archivo.read_text(encoding="utf-8") for archivo in CARPETA.glob("*.md"))
    for caso in casos:
        assert caso["review_id"][:8] not in texto, f"La skill usa el caso {caso['case_id']} del benchmark"


# --- Gemini usa la skill ---

def test_gemini_recibe_la_skill_y_el_formato():
    texto = instrucciones_del_agente()
    assert texto.startswith(cargar_skill(SKILL))
    assert texto.endswith(FORMATO_RESPUESTA)
