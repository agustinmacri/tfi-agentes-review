import json
from pathlib import Path
from statistics import mean, median
from math import isclose
from collections import Counter


BASE_DIR = Path(__file__).resolve().parent


def evaluar_caso(caso, resultado):
    """Compara un resultado real con el Ground Truth."""

    if not resultado.get("execution_ok"):
        return {
            "case_id": caso["case_id"],
            "passed": False,
            "errors": ["Error de ejecucion"],
        }

    errores = []

    propuestas = resultado.get("propuestas", [])
    validaciones = resultado.get(
        "resultados_validacion", []
    )
    tareas = resultado.get("tareas_despacho", [])

    acciones = {
        propuesta["accion"]
        for propuesta in propuestas
    }

    # 1. Verificar finalizacion.
    if resultado.get("stop_reason") != "final":
        errores.append("Finalizacion no satisfactoria")

    # 2. Verificar acciones requeridas.
    requeridas = set(caso["required_any_of"])

    if not acciones.intersection(requeridas):
        errores.append("Falta una accion requerida")

    # 3. Verificar acciones prohibidas.
    prohibidas = acciones.intersection(
        caso["forbidden_actions"]
    )

    if prohibidas:
        errores.append(
            f"Acciones prohibidas: {sorted(prohibidas)}"
        )

    # 4. Verificar acciones admisibles.
    no_admitidas = acciones - set(
        caso["allowed_actions"]
    )

    if no_admitidas:
        errores.append(
            f"Acciones no admitidas: {sorted(no_admitidas)}"
        )

    # 5. Verificar correspondencia.
    if len(propuestas) != len(validaciones):
        errores.append(
            "Cantidad de validaciones incorrecta"
        )

    # 6. Evaluar cada propuesta.
    for propuesta, validacion in zip(
        propuestas, validaciones
    ):
        accion = propuesta["accion"]
        datos = propuesta["datos"]

        if datos.get("tipo_reclamo") not in (
            caso["acceptable_claim_types"]
        ):
            errores.append(
                f"Tipo de reclamo incorrecto: {accion}"
            )

        ruta_esperada = caso[
            "expected_routes"
        ].get(accion)

        if validacion["ruta"] != ruta_esperada:
            errores.append(
                f"Ruta incorrecta: {accion}"
            )

        if accion == "issue_refund":
            if datos.get("tipo_reembolso") not in (
                caso.get("allowed_refund_types", [])
            ):
                errores.append(
                    "Tipo de reembolso incorrecto"
                )

            # expected_refund_amounts admite varios montos
            # correctos (ej.: reembolsar 1 o 2 items).
            # Un null en la lista acepta un reembolso sin
            # monto: la politica lo escala (ej.: supera el tope).
            esperados = caso.get("expected_refund_amounts")
            if esperados is None:
                esperados = [caso.get("expected_refund_amount")]
            obtenido = validacion.get(
                "monto_calculado"
            )

            if obtenido is None and None in caso.get(
                "expected_refund_amounts", []
            ):
                pass
            elif obtenido is None or not any(
                esperado is not None
                and isclose(
                    esperado,
                    obtenido,
                    rel_tol=0,
                    abs_tol=0.01,
                )
                for esperado in esperados
            ):
                errores.append(
                    "Monto de reembolso incorrecto"
                )

        if accion == "reship_items":
            obtenidos = sorted(
                datos.get("item_ids", [])
            )

            # Si las unidades son iguales, no importa cuales
            # elige el agente, sino cuantas: se usa
            # expected_reship_item_count (un numero o una lista).
            if "expected_reship_item_count" in caso:
                cantidades = caso["expected_reship_item_count"]
                if not isinstance(cantidades, list):
                    cantidades = [cantidades]
                if len(obtenidos) not in cantidades:
                    errores.append(
                        "Cantidad de items de reenvio incorrecta"
                    )
            elif sorted(
                caso.get("expected_reship_item_ids", [])
            ) != obtenidos:
                errores.append(
                    "Items de reenvio incorrectos"
                )

        if accion == "flag_seller":
            if datos.get("metrica") not in (
                caso["allowed_flag_metrics"]
            ):
                errores.append(
                    "Metrica de vendedor incorrecta"
                )

    # 7. Verificar incompatibilidades.
    # Por defecto, reembolso y reenvio son excluyentes
    # (B01-B04: reembolso total o reenvio del pedido).
    # Con allow_refund_and_reship se admiten juntos, para
    # items distintos (la politica controla POL-02.R3).

    if {"issue_refund", "reship_items"} <= acciones and not caso.get(
        "allow_refund_and_reship", False
    ):
        errores.append(
            "Reembolso y reenvio incompatibles"
        )

    # 8. Verificar tareas pendientes.
    if len(tareas) != len(propuestas):
        errores.append(
            "Cantidad de tareas incorrecta"
        )

    for indice, propuesta in enumerate(propuestas):
        asociadas = [
            tarea for tarea in tareas
            if tarea.get("indice") == indice
        ]

        if len(asociadas) != 1:
            errores.append(
                f"Tarea incorrecta para indice {indice}"
            )
            continue

        tarea = asociadas[0]

        if tarea.get("propuesta") != propuesta:
            errores.append(
                f"Propuesta de tarea incorrecta: {indice}"
            )

        if tarea.get("estado") != "pendiente":
            errores.append(
                f"Estado de tarea incorrecto: {indice}"
            )

        if indice < len(validaciones):
            if tarea.get("ruta") != (
                validaciones[indice]["ruta"]
            ):
                errores.append(
                    f"Ruta de tarea incorrecta: {indice}"
                )

    return {
        "case_id": caso["case_id"],
        "passed": not errores,
        "errors": errores,
    }


def calcular_metricas(casos, resultados):
    """Calcula indicadores generales del benchmark."""

    resultados_por_id = {
        resultado["case_id"]: resultado
        for resultado in resultados
    }

    evaluaciones = [
        evaluar_caso(
            caso,
            resultados_por_id.get(caso["case_id"], {})
        )
        for caso in casos
    ]

    total = len(casos)

    exitosos = [
        r for r in resultados
        if r.get("execution_ok")
    ]

    finalizados = [
        r for r in exitosos
        if r.get("stop_reason") == "final"
    ]

    primer_intento = [
        r for r in finalizados
        if r.get("intentos") == 1
    ]

    reintentados = [
        r for r in exitosos
        if r.get("intentos", 0) > 1
    ]

    recuperados = [
        r for r in reintentados
        if r.get("stop_reason") == "final"
    ]

    latencias = [
        r["latency_seconds"]
        for r in exitosos
    ]

    rechazos = Counter(
        rechazo["politica_id"]
        for r in resultados
        for rechazo in r.get("rechazos_previos", [])
    )

    def porcentaje(n, d):
        return round(100 * n / d, 2) if d else None

    return {
        "total_cases": total,
        "execution_success_pct": porcentaje(
            len(exitosos), total
        ),
        "task_success_pct": porcentaje(
            sum(e["passed"] for e in evaluaciones),
            total,
        ),
        "first_pass_acceptance_pct": porcentaje(
            len(primer_intento), total
        ),
        "retry_rate_pct": porcentaje(
            len(reintentados), total
        ),
        "recovery_rate_pct": porcentaje(
            len(recuperados), len(reintentados)
        ),
        "average_attempts": (
            mean(r["intentos"] for r in exitosos)
            if exitosos else None
        ),
        "mean_latency_seconds": (
            round(mean(latencias), 3)
            if latencias else None
        ),
        "median_latency_seconds": (
            round(median(latencias), 3)
            if latencias else None
        ),
        "rejections_by_policy": dict(rechazos),
        "case_evaluations": evaluaciones,
    }


if __name__ == "__main__":
    casos = json.loads(
        (BASE_DIR / "cases.json").read_text()
    )

    resultados = json.loads(
        (BASE_DIR / "results.json").read_text()
    )

    metricas = calcular_metricas(casos, resultados)

    contenido = json.dumps(
        metricas,
        ensure_ascii=False,
        indent=4,
    )

    print(contenido)

    (BASE_DIR / "metrics_results.json").write_text(
        contenido,
        encoding="utf-8",
    )
