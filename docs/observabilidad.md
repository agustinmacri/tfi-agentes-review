# Observabilidad y AgentOps — Olist Claims Agent

**Fecha:** 8 de diciembre de 2026
**Rama:** `feat/observabilidad-langfuse`
**Referencia académica:** Clase 15 — AI Agent Developer, ITBA.

## 1. Objetivo

Incorporar observabilidad al agente mediante Langfuse para comprender su trayectoria, diagnosticar errores y medir latencia, consumo de tokens y costos estimados.

## 2. Implementación

Se incorporó instrumentación explícita mediante Langfuse SDK 5.3.0.

Cada ejecución instrumentada permite observar:

- Carga del contexto desde PostgreSQL.
- Análisis del reclamo.
- Generaciones de Gemini.
- Validación de políticas.
- Reintentos.
- Preparación de tareas de despacho.
- Escalamiento.

La instrumentación no modifica las políticas comerciales ni registra explícitamente el contenido de los reclamos.

## 3. Configuración

Instalar las dependencias:

```bash
python -m pip install -r requirements.txt
```

Configurar las siguientes variables en `.env`:

```dotenv
LANGFUSE_ENABLED=true
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

Las claves deben obtenerse desde el proyecto de Langfuse. La URL debe corresponder a la región seleccionada.

La observabilidad es opcional y está desactivada por defecto.

## 4. Robustez

Se incorporaron los siguientes mecanismos:

- Timeout HTTP de Gemini de 30 segundos.
- Hasta 3 intentos del SDK de Gemini ante errores transitorios (408, 429, 500, 502, 503, 504).
- La pausa de revisión humana se registra como `pausa_revision_humana`, no como error, y sin el contenido del caso.
- Escalamiento determinístico ante errores de servidor, red y timeout.
- Protección frente a excepciones de telemetría.
- Preservación de las excepciones originales del agente.

Una falla de Gemini genera una propuesta `escalate_to_human`, que posteriormente pasa por el motor de políticas.

## 5. Integración con el benchmark

Cada caso genera una traza independiente identificada mediante `case_id` y `benchmark_run_id`.

Para ejecutar el benchmark:

```bash
LANGFUSE_ENABLED=true GEMINI_MODEL=gemini-3.1-flash-lite python -u -m benchmark.run_benchmark
```

Para calcular las métricas:

```bash
python -m benchmark.metrics
```

## 6. Resultados experimentales

Comparación entre las ejecuciones del 26/11 y 08/12 de 2026:

| Métrica | Baseline | Nueva ejecución |
|---|---:|---:|
| Execution success | 100% | 100% |
| Task success | 100% | 75% |
| First-pass acceptance | 25% | 50% |
| Retry rate | 75% | 50% |
| Recovery rate | 100% | 100% |
| Intentos promedio | 1,75 | 1,50 |
| Latencia promedio | 47,275 s | 9,872 s |
| Latencia mediana | 3,684 s | 2,937 s |

La reducción observada de latencia promedio fue del 79,1%. Dado el tamaño de la muestra y la variabilidad del modelo, no puede atribuirse causalmente a los cambios implementados.

## 7. Hallazgos

Una ejecución interrumpida permitió identificar que Gemini concentraba aproximadamente 180 segundos de procesamiento, mientras que la carga del contexto demoraba 0,20 segundos.

En el caso B01, Gemini propuso inicialmente un reembolso que fue rechazado por POL-01.T1. Durante el segundo intento ocurrió un ServerError.

El mecanismo de protección generó una propuesta de escalamiento humano, validada mediante POL-05.

El caso no cumplió los criterios de éxito del benchmark, pero el agente preservó un comportamiento seguro.

## 8. Testing

Se incorporaron seis tests para verificar:

- Escalamiento ante timeout.
- Desactivación de observabilidad.
- Continuidad ante fallas de inicialización de Langfuse.
- Preservación de errores del agente.
- Manejo de errores al registrar tokens.
- Manejo de errores de exportación.

Ejecutar:

```bash
LANGFUSE_ENABLED=false python -m pytest -q
```

Resultado verificado: **164 tests aprobados**.

## 9. Limitaciones y próximas mejoras

- Dataset inicial de cuatro casos y una ejecución por caso.
- Integrar los scores del benchmark con Langfuse.
- Ampliar los tests de fallas de telemetría.
- Verificar el timeout HTTP mediante pruebas controladas adicionales.
- Incorporar la instrumentación a los nuevos nodos de HITL.
- Establecer quality gates.
- Mejorar el registro de errores y métricas por tipo de falla.
- Diferenciar recuperación técnica de éxito funcional.
- Mantener la auditoría persistente independiente de Langfuse.

El timeout HTTP no constituye un límite global de ejecución. Los costos registrados son estimaciones de Langfuse y dependen de los datos de consumo disponibles.

La observabilidad no sustituye las políticas de autorización, la aprobación humana ni la auditoría de acciones.