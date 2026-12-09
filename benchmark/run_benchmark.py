import json
import os
import hashlib
import subprocess
import platform
from uuid import uuid4
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from src.agente.orquestador_gemini import agente_gemini
from src.agente.observabilidad import (
    observacion_segura,
    observabilidad_activa,
    registrar_resultado,
    enviar_trazas,
)


BASE_DIR = Path(__file__).resolve().parent
CASES_FILE = BASE_DIR / "cases.json"
RESULTS_FILE = BASE_DIR / "results.json"
METADATA_FILE = BASE_DIR / "run_metadata.json"


def cargar_casos():
    """Carga los casos del benchmark."""
    return json.loads(CASES_FILE.read_text(encoding="utf-8"))


def consultar_git(*args):
    """Consulta informacion de Git sin modificar el repo."""

    try:
        return subprocess.check_output(
            ["git", *args],
            cwd=BASE_DIR.parent,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()

    except (OSError, subprocess.CalledProcessError):
        return None


def generar_metadata():
    """Identifica las condiciones de una ejecucion."""

    estado_git = consultar_git("status", "--porcelain")

    return {
        "run_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": os.getenv(
            "GEMINI_MODEL",
            "gemini-3.8-flash",
        ),
        "git_commit": consultar_git("rev-parse", "HEAD"),
        "git_dirty": (bool(estado_git) if estado_git is not None else None),
        "dataset_hash": hashlib.sha256(CASES_FILE.read_bytes()).hexdigest(),
        "total_cases": len(cargar_casos()),
        "python_version": platform.python_version(),
        "observabilidad_activa": observabilidad_activa(),
    }


def ejecutar_caso(caso, run_id=None):
    """Ejecuta e instrumenta un caso individual."""

    inicio = perf_counter()

    with observacion_segura(
        name="olist.benchmark",
        as_type="span",
        metadata={
            "case_id": caso["case_id"],
            "benchmark_run_id": run_id,
        },
    ) as traza:
        try:
            estado_inicial = {
                "id_resena": caso["review_id"],
                "contexto_caso": None,
            }

            estado_final = agente_gemini.invoke(estado_inicial)

            resultados_validacion = [
                resultado.model_dump(mode="json")
                for resultado in estado_final.get("resultados_validacion", [])
            ]

            resultado = {
                "case_id": caso["case_id"],
                "review_id": caso["review_id"],
                "description": caso["description"],
                "execution_ok": True,
                "latency_seconds": round(perf_counter() - inicio, 3),
                "intentos": estado_final.get("intentos", 0),
                "propuestas": estado_final.get("propuestas", []),
                "resultados_validacion": resultados_validacion,
                "rechazos_previos": estado_final.get("rechazos_previos", []),
                "tareas_despacho": estado_final.get("tareas_despacho", []),
                "stop_reason": estado_final.get("stop_reason"),
                "error": None,
            }

        except Exception as error:
            resultado = {
                "case_id": caso["case_id"],
                "review_id": caso["review_id"],
                "execution_ok": False,
                "latency_seconds": round(perf_counter() - inicio, 3),
                "error": str(error),
            }

        # Enviar solamente indicadores tecnicos.
        # No enviar el contenido de los reclamos.
        registrar_resultado(
            traza,
            {
                "case_id": caso["case_id"],
                "execution_ok": resultado["execution_ok"],
                "latency_seconds": resultado["latency_seconds"],
                "intentos": resultado.get("intentos"),
                "stop_reason": resultado.get("stop_reason"),
                "cantidad_propuestas": len(resultado.get("propuestas", [])),
                "cantidad_rechazos": len(resultado.get("rechazos_previos", [])),
            },
        )

        return resultado


def ejecutar_benchmark():
    """Ejecuta todos los casos del dataset."""

    metadata = generar_metadata()
    casos = cargar_casos()
    resultados = []

    print(f"Casos a evaluar: {len(casos)}")

    try:
        for caso in casos:
            print(f"\nEjecutando {caso['case_id']}: {caso['description']}")

            resultado = ejecutar_caso(
                caso,
                run_id=metadata["run_id"],
            )

            resultados.append(resultado)

            print("Ejecucion:", resultado["execution_ok"])
            print("Tiempo:", resultado["latency_seconds"])
            print("Intentos:", resultado.get("intentos"))
            print("Stop reason:", resultado.get("stop_reason"))

            if resultado["error"]:
                print("Error:", resultado["error"])

        RESULTS_FILE.write_text(
            json.dumps(
                resultados,
                ensure_ascii=False,
                indent=4,
                default=lambda obj: (
                    obj.model_dump(mode="json")
                    if hasattr(obj, "model_dump")
                    else str(obj)
                ),
            ),
            encoding="utf-8",
        )

        METADATA_FILE.write_text(
            json.dumps(metadata, indent=4),
            encoding="utf-8",
        )

        print(f"\nResultados guardados en: {RESULTS_FILE}")

        return resultados

    finally:
        enviar_trazas()


if __name__ == "__main__":
    ejecutar_benchmark()
