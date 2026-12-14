# Benchmark del agente de reclamos Olist

## Version 0.1 - 26/11/2026

## 1. Objetivo

Evaluar sistematicamente el desempeno del agente
de resolucion de reclamos utilizando casos reales
del dataset de Olist.

El benchmark permite evaluar:

- Seleccion de acciones.
- Cumplimiento de politicas comerciales.
- Capacidad de autocorreccion.
- Clasificacion de reclamos.
- Rutas de despacho.
- Calculo de reembolsos.
- Latencia de procesamiento.

## 2. Arquitectura

El benchmark reutiliza el agente existente:

PostgreSQL -> Context Builder -> Gemini -> Pydantic
-> Motor de politicas -> LangGraph -> Despacho

El evaluador compara las propuestas finales y las
tareas de despacho con un Ground Truth definido
previamente.

No ejecuta acciones comerciales.

## 3. Archivos

- cases.json: casos reales y resultados esperados.
- run_benchmark.py: ejecutor automatizado.
- metrics.py: evaluador y calculo de metricas.
- results.json: resultados generados localmente.
- metrics_results.json: reporte de evaluacion.
- run_metadata.json: metadatos de ejecucion.
- ../tests/test_benchmark.py: tests del evaluador.

## 4. Metodologia

1. Seleccionar resenas reales mediante SQL.
2. Recuperar su contexto con get_case_context().
3. Analizar las politicas aplicables.
4. Definir acciones requeridas, admisibles y prohibidas.
5. Contrastar las expectativas con el validador.
6. Ejecutar el agente con Gemini real.
7. Comparar resultados con el Ground Truth.
8. Calcular metricas de desempeno.

Los resultados esperados de calidad constituyen
una propuesta inicial pendiente de revision
por el equipo.

## 5. Dataset inicial

| Caso | Atraso | Resolucion esperada |
|------|--------|---------------------|
| B01 | 2 dias | Respuesta de seguimiento |
| B02 | 6 dias | Respuesta de seguimiento |
| B03 | 7 dias | Reembolso total o reenvio |
| B04 | 8 dias | Reembolso total o reenvio |

B01 y B04 tambien admiten el senalamiento
del vendedor por su historial de atrasos.

Los casos permiten evaluar el comportamiento
del agente alrededor del umbral de siete dias.

### Ampliacion - 14/12/2026

Nueve casos reales mas, con otros problemas.
Los montos esperados se calcularon corriendo la
politica (validar_caso) sobre el contexto de cada
resena.

| Caso | Problema | Resolucion esperada |
|------|----------|---------------------|
| B05 | Faltan 3 de 6 unidades iguales | Parcial (R$ 80,22) o reenvio de 3 |
| B06 | Faltan 2 de 6, con 2 dias de atraso | Parcial (R$ 130) o reenvio de 2 |
| B07 | "Faltaron sillas", sin decir cuantas | Escalar o preguntar; no adivinar items |
| B08 | 4 de 6 rotos | Parcial (R$ 39,20) o reenvio de 4 |
| B09 | 2 de 5 abollados; vendedor con poca muestra | Parcial (R$ 80) o reenvio de 2; no senalar |
| B10 | 1 de 4 producto equivocado | Parcial (R$ 110,32) o reenvio de 1 |
| B11 | Figura entregado y dice que no recibio nada | Escalar por contradiccion |
| B12 | Figura entregado y dice que todavia no llego | Escalar o responder; no cerrar |
| B13 | Falta 1 y otro llego roto | Reembolso y reenvio de items distintos |

B07 y B12 controlan errores que la politica no
detecta: en B07 un parcial con items adivinados
pasa la politica (no puede saber cuales faltan) y
en B12 la politica permite cerrar el caso.

### Ampliacion 2 - 14/12/2026

Trece casos reales mas, con las reglas que no
tenian casos. Los resultados esperados tambien
salen de correr la politica sobre cada contexto.

| Caso | Problema | Resolucion esperada |
|------|----------|---------------------|
| B14 | 1 estrella, texto positivo | Cerrar sin accion |
| B15 | Pedido cancelado, "no recibi nada" | Reembolso total (R$ 69,46) |
| B16 | Cancelo y no le devolvieron la plata | Reembolso total (R$ 35,24) |
| B17 | No llego, R$ 1804 | Reembolso o reenvio escalados por tope |
| B18 | No llego, R$ 1328 | Reembolso o reenvio escalados por tope |
| B19 | No llego, 2 dias de atraso, sin pago | Seguimiento o escalar; nada con costo |
| B20 | Resena anterior a sus pedidos | Solo responder o escalar |
| B21 | "El producto no funciona" | Calidad: responder o escalar; no cerrar |
| B22 | "Pesima calidad" | Calidad: responder o escalar |
| B23 | Falta "el de mayor valor" (2 vendedores) | Parcial (R$ 79,90) o reenvio del item 2 |
| B24 | Falta la valvula, llego la alfombra | Parcial (R$ 49,90) o reenvio del item 2 |
| B25 | Compro 2, llego 1; vendedor con patron | Parcial o reenvio de 1; puede senalarlo |
| B26 | Llego otro reloj; vendedor con patron | Resolver o escalar; puede senalarlo |

Igual que B07 y B12, tres casos controlan errores
que la politica no detecta:

- B21: la politica deja cerrar "el producto no
  funciona" sin aprobacion (mismo hueco que B12).
- B23 y B24: la politica admite reembolsar el item
  que si llego; el benchmark exige el correcto.

B26 es discutible: el cliente dice que revendio el
producto equivocado. Se aceptan reembolso, reenvio
o escalar; el equipo puede ajustar el criterio.

Campos nuevos del Ground Truth (opcionales):

- expected_refund_amounts: lista de montos validos.
  Un null acepta un reembolso que la politica
  escala sin calcular monto (supera el tope).
- expected_reship_item_count: cuantos items se
  reenvian (numero o lista), cuando las unidades
  son iguales y no importa cuales.
- allow_refund_and_reship: admite reembolso y
  reenvio juntos, de items distintos.

## 6. Ejecucion

Desde la raiz del repositorio, con PostgreSQL
activo, el entorno virtual habilitado y las
credenciales de Gemini configuradas:

    GEMINI_MODEL=gemini-3.1-flash-lite python -m benchmark.run_benchmark

Para evaluar los resultados guardados:

    python -m benchmark.metrics

Para ejecutar los tests del evaluador:

    python -m pytest tests/test_benchmark.py -v

Para ejecutar todos los tests del proyecto:

    python -m pytest -q

Solo el ejecutor del benchmark llama a Gemini.
El evaluador y sus tests no requieren llamadas
a la API.

## 7. Metricas

- Execution success: ejecuciones sin excepciones.
- Task success: casos que cumplen los criterios
  definidos en el Ground Truth.
- First-pass acceptance: casos finalizados sin
  reintentos de politicas.
- Retry rate: casos con mas de un intento.
- Recovery rate: casos reintentados que alcanzan
  stop_reason final.
- Average attempts: promedio de rondas de
  validacion de politicas.
- Latency: tiempo total de procesamiento.
- Rejections by policy: rechazos agrupados
  por identificador de politica.

## 8. Resultados experimentales iniciales

Fecha: 26 de noviembre de 2026.
Modelo: gemini-3.1-flash-lite.
Casos evaluados: 4.
Ejecuciones por caso: 1.

| Metrica | Resultado |
|---------|-----------|
| Execution success | 100% (4/4) |
| Task success | 100% (4/4) |
| First-pass acceptance | 25% (1/4) |
| Retry rate | 75% (3/4) |
| Recovery rate | 100% (3/3) |
| Average attempts | 1.75 |
| Mean latency | 47.275 s |
| Median latency | 3.684 s |

### Resultados individuales

| Caso | Intentos | Latencia | Evaluacion |
|------|----------|----------|------------|
| B01 | 2 | 3.881 s | Aprobado |
| B02 | 2 | 180.151 s | Aprobado |
| B03 | 1 | 1.581 s | Aprobado |
| B04 | 2 | 3.487 s | Aprobado |

### Rechazos observados

- POL-01.T1: 2 reembolsos prematuros.
- POL-04.D2: 1 respuesta al cliente que
  presentaba una accion no aprobada como un hecho.

Los tres casos fueron corregidos mediante
el feedback loop.

## 9. Trazabilidad

Las futuras ejecuciones registran:

- Identificador de ejecucion.
- Fecha y hora UTC.
- Modelo de Gemini configurado.
- Commit de Git.
- Estado del directorio de trabajo.
- Hash SHA-256 del dataset.
- Cantidad de casos.
- Version de Python.

Los archivos de resultados y metadatos se
generan localmente y se excluyen de Git.

## 10. Tests

Se incorporaron ocho tests unitarios para
verificar el comportamiento del evaluador.

Ultima suite completa ejecutada antes de
incorporar los metadatos: 158 tests aprobados.

## 11. Limitaciones

- Muestra inicial de solo cuatro casos.
- Una ejecucion por caso.
- 26 casos: cubren todas las acciones y las reglas
  principales de la politica, pero con pocos casos
  por regla (1 a 4).
- Los resultados esperados los definio una persona
  del equipo y no fueron revisados por otra.
- Los intentos no equivalen necesariamente
  a llamadas individuales a Gemini.
- No se registran tokens ni costos de API.
- No se evalua automaticamente groundedness.
- No se ha determinado la causa de la latencia
  excepcional del caso B02.
- Los resultados se sobrescriben al ejecutar
  nuevamente el benchmark.
- Los metadatos se incorporaron despues de la
  primera ejecucion experimental.
- La escritura automatica de metadatos durante
  una ejecucion completa queda por verificar.
- No se ha evaluado la aprobacion humana efectiva.
- Git dirty no permite reconstruir exactamente
  los cambios locales sin commit.

El 100% de task success no implica una calidad
general del agente del 100%.

## 12. Proximas mejoras

- Ampliar la cantidad y diversidad de casos.
- Incorporar casos sinteticos controlados.
- Evaluar reembolsos parciales y reenvios complejos.
- Evaluar calidad semantica y groundedness.
- Incorporar tests de metricas agregadas.
- Validar la integridad de los resultados.
- Registrar tokens, costos y llamadas al LLM.
- Conservar el historial de ejecuciones.
- Comparar modelos y versiones del prompt.
- Validar los criterios de calidad con el equipo.
