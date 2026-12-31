-- cerebro-planner: projects -> stages -> tasks. The runner (db.py) already created the schema and
-- its `schema_migrations` table.
--
-- `memory_context` and `docs_category` are slugs of other modules kept as plain references: no
-- cross-schema access, nothing copied. `created_by_user_id` / `owner_user_id` reference
-- cerebro_auth.users.id (no FK: cross-schema, as in the other modules).

CREATE TABLE cerebro_planner.projects (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug                TEXT UNIQUE NOT NULL,
    name                TEXT NOT NULL,
    description         TEXT,
    target_date         DATE,
    memory_context      TEXT,
    docs_category       TEXT,
    created_by_user_id  UUID,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at         TIMESTAMPTZ
);

-- A stage's state (pending, in progress, done) is derived from its tasks, never stored.
CREATE TABLE cerebro_planner.stages (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id   UUID NOT NULL REFERENCES cerebro_planner.projects(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    position     INTEGER NOT NULL,
    start_date   DATE,
    target_date  DATE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- lets tasks require a stage of their own project
    UNIQUE (project_id, id),
    CHECK (start_date <= target_date)
);
CREATE UNIQUE INDEX stages_name_idx ON cerebro_planner.stages (project_id, lower(name));

CREATE TABLE cerebro_planner.tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id      UUID NOT NULL REFERENCES cerebro_planner.projects(id) ON DELETE CASCADE,
    stage_id        UUID NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT,
    status          TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','in_progress','blocked','done')),
    blocked_reason  TEXT,
    start_date      DATE,
    due_date        DATE,
    -- order within the column (project + status); only the relative order means something
    position        INTEGER NOT NULL,
    created_by      TEXT,
    owner_user_id   UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- first time it went to in_progress or blocked (cleared if it goes back to pending)
    started_at      TIMESTAMPTZ,
    -- when it was done; cleared when it is reopened
    completed_at    TIMESTAMPTZ,
    CHECK (start_date <= due_date),
    CHECK (blocked_reason IS NULL OR status = 'blocked'),
    FOREIGN KEY (project_id, stage_id) REFERENCES cerebro_planner.stages(project_id, id) ON DELETE CASCADE
);
CREATE INDEX tasks_column_idx ON cerebro_planner.tasks (project_id, status, position);
CREATE INDEX tasks_stage_idx ON cerebro_planner.tasks (stage_id);
CREATE INDEX tasks_owner_idx ON cerebro_planner.tasks (owner_user_id);
CREATE INDEX tasks_due_idx ON cerebro_planner.tasks (due_date) WHERE due_date IS NOT NULL;

-- Every status a task has had, its creation included (from_status NULL): kept so that indicators over time can be computed later.
CREATE TABLE cerebro_planner.task_status_history (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id      UUID NOT NULL REFERENCES cerebro_planner.tasks(id) ON DELETE CASCADE,
    from_status  TEXT CHECK (from_status IN ('pending','in_progress','blocked','done')),
    to_status    TEXT NOT NULL CHECK (to_status IN ('pending','in_progress','blocked','done')),
    changed_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    changed_by   TEXT
);
CREATE INDEX task_status_history_task_idx ON cerebro_planner.task_status_history (task_id, changed_at, id);
