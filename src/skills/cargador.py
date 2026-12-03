# Carga una skill desde src/skills/<nombre>/ y la arma como texto para el LLM.
#
# Una skill es una carpeta con un SKILL.md (encabezado + procedimiento) y los archivos de
# recursos que lista su encabezado. Los huecos {{NOMBRE}} se completan desde el código,
# para que los números y las fichas de las acciones tengan una sola fuente.

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, get_args, get_origin

from src.politicas import parametros
from src.tools.acciones import ACCIONES


CARPETA_SKILLS = Path(__file__).parent

PATRON_HUECO = re.compile(r"\{\{([A-Z_]+)\}\}")


# --- Lectura de la carpeta ---

def leer_encabezado(texto: str) -> tuple[dict, str]:
    """Separa el encabezado (entre líneas '---') del cuerpo.

    Acepta solo lo que usan nuestras skills: 'clave: valor' y listas con '  - item'.
    """
    if not texto.startswith("---\n"):
        raise ValueError("El SKILL.md tiene que empezar con un encabezado entre líneas '---'.")
    encabezado, cuerpo = texto[4:].split("\n---\n", 1)

    datos: dict = {}
    clave_lista = None
    for linea in encabezado.splitlines():
        if linea.startswith("  - ") and clave_lista:
            datos[clave_lista].append(linea[4:].strip())
            continue
        clave, _, valor = linea.partition(":")
        if valor.strip():
            datos[clave.strip()] = valor.strip()
            clave_lista = None
        else:
            datos[clave.strip()] = []
            clave_lista = clave.strip()
    return datos, cuerpo.strip()


# --- Valores que se completan desde el código ---

def _formatear_numero(valor) -> str:
    # 1000.0 → "1000"; 0.5 → "0.5"
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _formatear_flete(incluye: bool) -> str:
    return "incluye el flete" if incluye else "no incluye el flete"


def _describir_tipo(anotacion) -> str:
    if get_origin(anotacion) is Literal:
        return "uno de: " + ", ".join(f"`{valor}`" for valor in get_args(anotacion))
    if get_origin(anotacion) is list:
        return "lista de " + _describir_tipo(get_args(anotacion)[0])
    return {str: "texto", int: "entero", float: "número", bool: "true o false"}.get(anotacion, str(anotacion))


def _restricciones(campo) -> list[str]:
    reglas = []
    for meta in campo.metadata:
        if getattr(meta, "min_length", None) is not None:
            reglas.append(f"mínimo {meta.min_length}")
        if getattr(meta, "max_length", None) is not None:
            reglas.append(f"máximo {meta.max_length}")
    return reglas


def fichas_de_acciones() -> str:
    """Genera la lista de acciones y sus campos desde src/tools/acciones.py."""
    bloques = []
    for nombre, modelo in ACCIONES.items():
        lineas = [f"### {nombre}", "", " ".join((modelo.__doc__ or "").split()), ""]
        for campo_nombre, campo in modelo.model_fields.items():
            partes = [_describir_tipo(campo.annotation)]
            partes += _restricciones(campo)
            if not campo.is_required():
                partes.append("opcional")
            linea = f"- `{campo_nombre}` ({'; '.join(partes)})"
            if campo.description:
                linea += f": {campo.description}"
            lineas.append(linea)
        bloques.append("\n".join(lineas))
    return "\n\n".join(bloques)


def valores_del_codigo() -> dict[str, str]:
    """Todo lo que puede ir en un hueco {{NOMBRE}}."""
    valores = {
        nombre: _formatear_numero(valor)
        for nombre, valor in vars(parametros).items()
        if nombre.isupper() and isinstance(valor, (int, float)) and not isinstance(valor, bool)
    }
    valores["FLETE_EN_TOTAL"] = _formatear_flete(parametros.FLETE_EN_TOTAL)
    valores["FLETE_EN_PARCIAL"] = _formatear_flete(parametros.FLETE_EN_PARCIAL)
    valores["FICHAS_DE_ACCIONES"] = fichas_de_acciones()
    return valores


def completar_huecos(texto: str, valores: dict[str, str]) -> str:
    """Reemplaza cada {{NOMBRE}}. Un hueco sin valor es un error, no un texto que el LLM lee tal cual."""
    faltantes = sorted(set(PATRON_HUECO.findall(texto)) - valores.keys())
    if faltantes:
        raise ValueError(f"La skill tiene huecos sin valor en el código: {', '.join(faltantes)}")
    return PATRON_HUECO.sub(lambda m: valores[m.group(1)], texto)


# --- Punto de entrada ---

@lru_cache
def cargar_skill(nombre: str) -> str:
    """Devuelve el texto completo de la skill: SKILL.md + sus recursos, con los huecos completos."""
    carpeta = CARPETA_SKILLS / nombre
    archivo_skill = carpeta / "SKILL.md"
    if not archivo_skill.exists():
        raise FileNotFoundError(f"No existe la skill '{nombre}' ({archivo_skill}).")

    encabezado, cuerpo = leer_encabezado(archivo_skill.read_text(encoding="utf-8"))
    if encabezado.get("name") != nombre:
        raise ValueError(f"El name del SKILL.md ('{encabezado.get('name')}') no coincide con la carpeta ('{nombre}').")

    partes = [cuerpo]
    for recurso in encabezado.get("recursos", []):
        partes.append((carpeta / recurso).read_text(encoding="utf-8").strip())

    return completar_huecos("\n\n---\n\n".join(partes), valores_del_codigo())
