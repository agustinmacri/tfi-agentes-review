-- Tablas que escribe el agente. Ver el modelo de datos en la propuesta.

-- Un caso = una reseña. Una reseña puede cubrir varios pedidos:
-- los pedidos del caso salen de olist.order_reviews por review_id.
CREATE TABLE app.cases (
    case_id       SERIAL PRIMARY KEY,
    review_id     TEXT UNIQUE NOT NULL,      -- re-ejecutar el disparador no duplica casos
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'in_progress', 'awaiting_approval', 'done', 'escalated', 'failed')),
    agent_summary TEXT,                      -- diagnóstico del agente
    thread_id     TEXT,                      -- hilo de LangGraph del último procesamiento (para reanudar)
    intentos      INT,                       -- propuestas que hizo el agente hasta pasar la política (1 = al primer intento)
    stop_reason   TEXT,                      -- final, max_reintentos o sin_propuestas
    modelo        TEXT,                      -- el modelo que propuso (vacío si no fue un LLM)
    version_prompt TEXT,                     -- huella del texto que recibió el modelo
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ
);

CREATE TABLE app.actions (
    action_id    SERIAL PRIMARY KEY,
    case_id      INT NOT NULL REFERENCES app.cases,
    indice       INT NOT NULL,               -- posición entre las propuestas del agente; -1 = el caso completo escalado
    action_type  TEXT NOT NULL
                 CHECK (action_type IN ('refund', 'reship', 'flag_seller', 'reply', 'escalate', 'close')),
    params       JSONB,                      -- lo que propuso el agente
    reasoning    TEXT,                       -- por qué (se le muestra a quien aprueba)
    politica_id  TEXT,                       -- la regla que decidió (POL-01.P, POL-05...)
    motivo_politica TEXT,                    -- la explicación de esa regla
    monto        NUMERIC(10, 2),             -- calculado por la política, no por el LLM
    status       TEXT NOT NULL
                 CHECK (status IN ('proposed', 'pending_approval', 'approved', 'rejected', 'executed')),
    decided_by   TEXT,                       -- 'auto' o quien revisó
    final_params JSONB,                      -- lo que se ejecutó, si la persona lo modificó
    comentario   TEXT,                       -- lo que escribió quien revisó
    resuelto_por_fuera BOOLEAN NOT NULL DEFAULT FALSE,  -- rechazada, pero la persona se ocupa fuera del sistema
    decided_at   TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (case_id, indice)                 -- registrar dos veces el mismo caso no duplica acciones
);

-- Reloj simulado: los datos son de 2018, cada "día siguiente" carga las reseñas de ese día.
CREATE TABLE app.reloj (
    id    BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (id),   -- una sola fila
    fecha DATE NOT NULL
);

CREATE TABLE app.tool_calls (
    call_id    SERIAL PRIMARY KEY,
    case_id    INT NOT NULL REFERENCES app.cases,
    step       INT NOT NULL,                 -- orden dentro de la ejecución
    tool_name  TEXT NOT NULL,
    input      JSONB,
    output     JSONB,
    latency_ms INT,
    error      TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ON app.cases (status);
CREATE INDEX ON app.actions (case_id);
CREATE INDEX ON app.actions (status);
CREATE INDEX ON app.tool_calls (case_id);
