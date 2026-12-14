# Olist Claims Agent

Trabajo final del curso **Developer de Agentes de AI (ITBA)**.

Un agente que lee reseñas negativas de pedidos de e-commerce, verifica lo que dice el cliente contra la base de datos y propone una acción: reembolso, reenvío, marcar al vendedor, responder o escalar. Las acciones con costo las aprueba una persona.

**Regla de diseño:** el LLM lee e interpreta, el código verifica y pone los límites (política), el humano aprueba lo que cuesta plata.

📄 Propuesta completa (diseño, evaluación y plan de trabajo): [`docs/propuesta.md`](docs/propuesta.md)

## Dataset

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce): ~99k pedidos reales (2016-2018) en 9 CSVs vinculados: pedidos, ítems, reseñas, vendedores, clientes, productos, pagos, geolocalización y la traducción de categorías al inglés.

Los datos **no se suben al repo** (`data/` está en `.gitignore`). Cada uno los descarga localmente:

```bash
curl -L -o data/olist.zip https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce
unzip data/olist.zip -d data/
rm data/olist.zip
```

No hace falta cuenta de Kaggle para esta descarga.

## Base de datos (Postgres en Docker)

Requisitos: Docker Desktop abierto y los CSVs ya descargados en `data/`.

📘 Guía paso a paso (Mac y Windows, cómo probarla y qué hacer si algo falla): [`docs/base_de_datos.md`](docs/base_de_datos.md)

```bash
cp .env.example .env      # y cambiar la contraseña
docker compose up -d
```

Levanta la base y la app (ver [La app](#la-app)). La primera vez, Postgres crea las tablas y carga los CSVs solo (unos segundos), y Docker construye la imagen de la app, que tarda **unos minutos** porque instala las dependencias de Python. Si solo querés la base: `docker compose up -d db`. Queda escuchando en `localhost:5432` (o el puerto que pongas en `POSTGRES_PORT`).

| Schema | Qué tiene |
|---|---|
| `olist` | Los datos del dataset, solo lectura. `geolocation` queda afuera porque el agente no la usa. |
| `app` | Lo que escribe el agente: `cases` (la cola), `actions` (propuestas y decisiones), `reloj` (fecha simulada), `tool_calls`. |
| `checkpoints` | Las tablas de LangGraph para pausar y reanudar casos. |

Hay dos usuarios, con las contraseñas que pongas en `.env`:

| Usuario | Para qué | Permisos |
|---|---|---|
| `olist` (`POSTGRES_USER`) | Cargar datos y explorar | Dueño de todo |
| `agent` (`AGENT_DB_USER`) | El agente | `olist`: solo lectura. `app`: leer, insertar y actualizar; **sin** `DELETE`, `DROP` ni `CREATE`. `checkpoints`: crea y usa las tablas de LangGraph (solo en ese esquema) |

El agente se conecta siempre con `agent`: si un bug o el LLM intenta algo raro, la base lo frena.

Para entrar con `psql`:

```bash
docker exec -it olist_db psql -U olist -d olist
```

> ⚠️ **Los scripts de `db/init/` solo corren cuando la base está vacía.** Si cambiás un `.sql` y no pasa nada, borrá el volumen y volvé a levantar: `docker compose down -v && docker compose up -d`. Esto borra también lo que haya escrito el agente en `app`.

**Ojo con las reseñas:** una misma reseña puede cubrir varios pedidos del mismo cliente (Olist parte el carrito en un pedido por vendedor). Por eso `order_reviews` tiene clave `(review_id, order_id)` y no se deduplica por `review_id`.

## La app

Una interfaz en Streamlit para operar el agente: la cola de casos, el reclamo, el grafo del agente paso a paso y la revisión humana.

**Con Docker (base + app):**

```bash
docker compose up -d --build
```

y abrir http://localhost:8501. Necesita `GEMINI_API_KEY` en el `.env`. La primera vez tarda unos minutos en construir la imagen; las siguientes, segundos.

**Sin Docker la app** (la base sigue en Docker), desde la raíz del repo y con el entorno de Python activo:

```bash
streamlit run app.py
```

Cómo se usa:

1. **Simular día siguiente** carga como casos las reseñas de 1 o 2 estrellas del día siguiente de la fecha simulada. Con **Mover el reloj** se elige desde cuándo empezar: los datos arrancan en octubre de 2016 con muy pocas reseñas por día; desde 2018 hay unas 20.
2. Elegir un caso de la lista y **Procesar este caso**: el grafo se ilumina nodo a nodo mientras el agente trabaja (cada caso es una llamada a Gemini o más, si la política le rechaza propuestas).
3. Si el caso necesita una persona, a la derecha aparece la hoja: aprobar, rechazar (con la opción "lo resuelvo por fuera") o modificar. Si una decisión no cumple la política, se vuelve a preguntar con el motivo.
4. Un caso terminado muestra lo que quedó registrado en `app.actions`, y el grafo permite repasar el recorrido paso a paso, sin volver a llamar a Gemini.

Si Gemini devuelve un error (por ejemplo, la cuota del plan gratuito), el caso queda como fallido y se puede volver a la cola.

## Evaluación

El agente se evalúa con un benchmark de **26 reseñas reales** de Olist, cada una con su respuesta correcta definida de antemano: qué acciones son obligatorias, cuáles están prohibidas, qué ruta debe tomar cada una (registrar, aprobar o escalar) y el monto esperado. Los montos y rutas esperados se calcularon corriendo la política sobre el contexto de cada reseña.

Cubre demora, no recibido, faltantes, daño, producto incorrecto, calidad, contradicciones entre el texto y los datos, pedidos cancelados, reembolsos que superan el tope, datos faltantes, reseñas positivas con puntaje bajo y vendedores con mal historial.

**Resultados (14/12/2026, `gemini-3.8-flash`, dos corridas de los 26 casos):**

| Métrica | Corrida 1 | Corrida 2 |
|---|---|---|
| Casos correctos | 24/26 (92,3%) | 25/26 (96,2%) |
| Aceptados por la política en el primer intento | 96,2% | 96,2% |
| Latencia mediana por caso | 16,4 s | 17,7 s |

- En 25 de los 26 casos el agente propuso las mismas acciones en las dos corridas.
- B21 falló solo en la corrida 1, por un error del servidor de Gemini: el agente escaló el caso a una persona, que es el comportamiento seguro.
- B22 falló en las dos: ante una queja de calidad, el agente cierra el caso con una respuesta al cliente. La política lo permite; el benchmark espera que lo vea una persona. Queda documentado como decisión a revisar.

**Lo que mostró:** en cinco casos la política deja pasar una propuesta incorrecta, porque no puede verificar cómo el agente leyó el texto del cliente (por ejemplo, reembolsar el ítem que sí llegó o cerrar un reclamo). El benchmark los detecta: la política controla los datos y la evaluación controla la interpretación.

**Para reproducirlo:**

1. Tener la base levantada con los datos de Olist (ver [Base de datos](#base-de-datos-postgres-en-docker)) y `GEMINI_API_KEY` en el `.env`.

2. Correr el benchmark con el mismo modelo que usamos y calcular las métricas:

```bash
python -m benchmark.run_benchmark
python -m benchmark.metrics
```

En PowerShell, el modelo se fija antes: `$env:GEMINI_MODEL="gemini-3.8-flash"`, y después se corren los mismos dos comandos.

3. Comparar con las corridas versionadas en [`benchmark/resultados/`](benchmark/resultados/). Cada corrida tarda unos minutos (26 casos, una o más llamadas a Gemini por caso). Como el modelo no es determinístico, el resultado puede variar en uno o dos casos entre corridas.

El evaluador se puede verificar sin la base ni Gemini: `python -m pytest tests/test_benchmark.py -q`.
```

📊 Casos, métricas, las cuatro corridas y las limitaciones: [`benchmark/README.md`](benchmark/README.md). Resultados versionados en [`benchmark/resultados/`](benchmark/resultados/).

## Estructura

```
olist_claims_agent/
├── data/              # CSVs de Olist (locales, no se versionan)
├── db/init/           # SQL y scripts que Postgres corre al crear la base
├── docs/              # propuesta y guías
├── notebooks/         # exploración y pruebas
├── benchmark/         # 26 casos de evaluación, evaluador, métricas y resultados versionados
├── src/
│   ├── agente/        # el grafo de LangGraph: nodos, Gemini, revisión humana, persistencia
│   ├── politicas/     # las reglas que deciden cada acción (el código decide, no el LLM)
│   ├── tools/         # las 6 acciones que puede proponer el LLM
│   ├── skills/        # la skill verificar-reclamo: procedimiento, políticas y ejemplos para Gemini
│   ├── interfaz/      # piezas de la app que no dependen de Streamlit (dibujo del grafo, recorrido)
│   ├── database/      # conexión a Postgres (usuario agent)
│   ├── queries/       # consultas de lectura: las corre el código, no el LLM
│   ├── cola.py        # la cola de casos y el reloj simulado
│   ├── context.py     # arma el paquete de contexto de cada caso, a la fecha de la reseña
│   └── serialization.py  # único punto de conversión a JSON
├── tests/
├── app.py             # la interfaz (Streamlit)
├── Dockerfile         # imagen de la app
├── docker-compose.yml # base + app
└── .env.example
```

📐 Cómo se llaman las funciones entre sí y qué devuelve el paquete de contexto: [`docs/arquitectura.md`](docs/arquitectura.md)

**`queries/` no son herramientas del LLM.** Las consultas de lectura las corre el código antes de llamar al LLM y se le pasan como contexto. Las herramientas (*tools*) son las acciones que el LLM elige (`issue_refund`, `flag_seller`, …) y están en `src/tools/`. Ver `docs/propuesta.md`, sección 3.

### Requisitos de Python

**Python 3.10 o más nuevo** (usamos 3.12; está fijado en `.python-version`). El código usa tipos como `dict | None`, que no existen en versiones anteriores. Ojo en Mac: el `python3` que viene con el sistema suele ser 3.9 y falla al importar con `TypeError: unsupported operand type(s) for |`. Para chequear:

```bash
python3 --version
```

Si da 3.9 o menos, instalá una versión nueva (por ejemplo con `brew install python@3.12` o `pyenv install 3.12`) y creá el entorno con ella:

```bash
python3.12 -m venv .venv
source .venv/bin/activate      # en Windows: .venv\Scripts\activate
```

### Tests

La mayoría necesita la base levantada (`docker compose up -d`):

```bash
pip install -r requirements.txt
python -m pytest -q
```

Los tests del evaluador del benchmark no necesitan la base ni Gemini: `python -m pytest tests/test_benchmark.py -q`

## Estado

🚧 En construcción: base de datos lista; falta el agente.
