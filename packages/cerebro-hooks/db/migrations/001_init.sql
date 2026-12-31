-- cerebro-hooks: scheduled webhooks and commands. The runner (db.py) already created the schema.

CREATE TABLE cerebro_hooks.scripts (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name               TEXT UNIQUE NOT NULL,
    content            TEXT NOT NULL,
    size_bytes         INTEGER NOT NULL,
    created_by         TEXT,
    created_by_user_id UUID,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE cerebro_hooks.hooks (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name               TEXT UNIQUE NOT NULL,
    description        TEXT,
    kind               TEXT NOT NULL CHECK (kind IN ('webhook','command')),
    enabled            BOOLEAN NOT NULL DEFAULT true,
    run_at             TIMESTAMPTZ,
    cron               TEXT,
    timezone           TEXT NOT NULL DEFAULT 'UTC',
    next_run_at        TIMESTAMPTZ,
    timeout_seconds    INTEGER NOT NULL,
    method             TEXT,
    url                TEXT,
    headers            JSONB NOT NULL DEFAULT '[]'::jsonb,
    body               TEXT,
    retries            INTEGER NOT NULL DEFAULT 0 CHECK (retries BETWEEN 0 AND 3),
    command            TEXT,
    script_id          UUID REFERENCES cerebro_hooks.scripts(id),
    script_args        TEXT[] NOT NULL DEFAULT '{}',
    created_by         TEXT,
    created_by_user_id UUID,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((run_at IS NULL) <> (cron IS NULL)),
    CHECK (CASE kind
               WHEN 'webhook' THEN method IS NOT NULL AND url IS NOT NULL AND command IS NULL AND script_id IS NULL
               ELSE method IS NULL AND url IS NULL AND (command IS NULL) <> (script_id IS NULL)
           END)
);

CREATE INDEX hooks_due_idx ON cerebro_hooks.hooks (next_run_at) WHERE enabled;

CREATE TABLE cerebro_hooks.runs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    hook_id       UUID NOT NULL REFERENCES cerebro_hooks.hooks(id) ON DELETE CASCADE,
    trigger       TEXT NOT NULL CHECK (trigger IN ('schedule','manual')),
    scheduled_for TIMESTAMPTZ,
    status        TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running','success','failed')),
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    heartbeat_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    attempts      INTEGER NOT NULL DEFAULT 0,
    http_status   INTEGER,
    exit_code     INTEGER,
    output        TEXT,
    error         TEXT
);

-- A hook never runs twice at once, whatever the number of API processes.
CREATE UNIQUE INDEX runs_one_running_idx ON cerebro_hooks.runs (hook_id) WHERE status = 'running';
CREATE INDEX runs_hook_started_idx ON cerebro_hooks.runs (hook_id, started_at DESC);
