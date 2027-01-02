# Planner schema {#data-planner}

Owned by `cerebro-planner`. Migrations: `packages/cerebro-planner/db/migrations/` (`001` to `006`), applied by `cerebro_planner.db.apply_migrations`.

## Diagram {#diagram}

```mermaid
erDiagram
  projects ||--o{ stages : "has"
  projects ||--o{ tasks : "has"
  stages ||--o{ tasks : "groups"
  tasks ||--o{ task_ranks : "personal order"
  projects ||--o{ project_ranks : "personal order"
  tasks ||--o{ task_status_history : "status changes"
  projects {
    uuid id PK
    text slug UK
    text name
    text description
    text status
    date target_date
    text memory_context
    text docs_category
    boolean owns_memory_context
    boolean owns_docs_category
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
    timestamptz archived_at
  }
  stages {
    uuid id PK
    uuid project_id FK
    text name
    integer position
    date start_date
    date target_date
    timestamptz created_at
    timestamptz updated_at
  }
  tasks {
    uuid id PK
    uuid project_id FK
    uuid stage_id FK
    text title
    text description
    text status
    text blocked_reason
    date start_date
    date due_date
    time start_time
    time due_time
    text timezone
    integer position
    text created_by
    uuid owner_user_id
    timestamptz created_at
    timestamptz updated_at
    timestamptz started_at
    timestamptz completed_at
  }
  task_ranks {
    uuid user_id PK
    uuid task_id PK
    integer position
  }
  project_ranks {
    uuid user_id PK
    uuid project_id PK
    integer position
  }
  task_status_history {
    bigint id PK
    uuid task_id FK
    text from_status
    text to_status
    timestamptz changed_at
    text changed_by
  }
```

Every schema also has `schema_migrations` (below). The diagram leaves it out.

## Tables {#tables}

### `cerebro_planner.project_ranks` {#project_ranks}

The order each person gives their own list of projects. It never changes a project.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `user_id` | `uuid` | no | none | Whose order it is. Tokens of no user share the nil UUID. |
| `project_id` | `uuid` | no | none | The project. |
| `position` | `integer` | no | none | Place in that person's list. |

**Constraints and indexes.**

- Primary key `(user_id, project_id)`; `ON DELETE CASCADE` from `projects`; an index on the project.

**Lifecycle.** Renumbered each time a project is placed.

**Code.** `api.py` (`rank_project`, `list_projects`).

### `cerebro_planner.projects` {#projects}

A project: the container of stages and tasks.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `slug` | `text` | no | none | Address of the project; also what token and group scopes name. It cannot be changed. |
| `name` | `text` | no | none | Display name. |
| `description` | `text` | yes | none | What the project is. |
| `target_date` | `date` | yes | none | When it should be done. |
| `memory_context` | `text` | yes | none | Slug of the project's memory context: its own, or a link to an existing one. |
| `docs_category` | `text` | yes | none | Slug of its document category: its own, or a link. |
| `owns_memory_context` | `boolean` | no | `false` | The context was created for the project, and is archived and deleted with it. |
| `owns_docs_category` | `boolean` | no | `false` | The same, for the category. |
| `created_by_user_id` | `uuid` | yes | none | Creator (no FK). Only they or an admin change the project. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change of its own fields. |
| `archived_at` | `timestamptz` | yes | none | Set when the project is archived; NULL = not. |
| `status` | `text` | no | `'active'` | `active`, `paused`, `done` or `cancelled`; informative. |

**Constraints and indexes.**

- `UNIQUE (slug)`.

**Lifecycle.** Creating the project creates its context and category. Archiving sets `archived_at`: the project and its tasks leave listings, nothing is created or edited in it, and its own context and category are archived. Deleting cascades to stages, tasks and history, and also deletes its own context and category with everything in them; it needs `force` while there are tasks, memories or documents.

**Code.** `api.py` (`create_project`, `update_project`, `set_archived`, `delete_project`, `list_projects`), `spaces.py`.

### `cerebro_planner.stages` {#stages}

The ordered steps of a project. A stage's state is derived from its tasks and never stored.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `project_id` | `uuid` | no | none | Project. |
| `name` | `text` | no | none | Name, unique in the project whatever the case. |
| `position` | `integer` | no | none | Place among the stages, from 0. |
| `start_date` | `date` | yes | none | Planned start. |
| `target_date` | `date` | yes | none | When it should be done. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change. |

**Constraints and indexes.**

- `UNIQUE (project_id, id)`, so that a task can require a stage of its own project. `stages_name_idx`, unique on `(project_id, lower(name))`. `CHECK (start_date <= target_date)`. `ON DELETE CASCADE` from `projects`.

**Lifecycle.** Added, renamed, reordered and deleted by the project's creator or an admin; positions are renumbered after each change.

**Code.** `api.py` (`add_stage`, `update_stage`, `delete_stage`, `order_stages`, `stage_rows`).

### `cerebro_planner.tasks` {#tasks}

A unit of work, in one stage and one column of the board.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `project_id` | `uuid` | no | none | Project. |
| `stage_id` | `uuid` | no | none | Stage of that project. |
| `title` | `text` | no | none | What has to be done. |
| `description` | `text` | yes | none | Details, in Markdown. |
| `status` | `text` | no | `'pending'` | `pending`, `in_progress`, `blocked` or `done`. |
| `blocked_reason` | `text` | yes | none | Why it is blocked; only while it is. |
| `start_date` | `date` | yes | none | Planned start. |
| `due_date` | `date` | yes | none | Deadline. |
| `position` | `integer` | no | none | Order inside its column (project and status). |
| `created_by` | `text` | yes | none | Name recorded as author. |
| `owner_user_id` | `uuid` | yes | none | Owner (no FK); NULL = only unrestricted callers, or a shared project. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change. |
| `started_at` | `timestamptz` | yes | none | First time it left `pending`; cleared if it goes back. Not set by a direct `pending` to `done`. |
| `completed_at` | `timestamptz` | yes | none | When it became `done`; cleared when reopened. |
| `start_time` | `time without time zone` | yes | none | Planned start time; NULL = all day. |
| `due_time` | `time without time zone` | yes | none | Time it is due; NULL = all day. |
| `timezone` | `text` | yes | none | IANA zone of both times; set only when there is one. |

**Constraints and indexes.**

- `CHECK` on `status`; `CHECK (start_date <= due_date)`; times: A time needs its date and `timezone`, and on a single day `start_time <= due_time`; `blocked_reason` only with `blocked`. `FOREIGN KEY (project_id, stage_id)` to `stages`, `ON DELETE CASCADE`, as from `projects`.
- `tasks_column_idx` for the board, `tasks_stage_idx`, `tasks_owner_idx`, and `tasks_due_idx`, partial on a set `due_date`.

**Lifecycle.** Created at the end of its project; `position` is one order per project, that a status change keeps. Deleting is permanent.

**Code.** `api.py` (`create_task`, `update_task`, `move_task`, `delete_task`, `list_tasks`, `record_status`).

### `cerebro_planner.task_status_history` {#task_status_history}

Every status a task has had, so that indicators over time can be computed later. No endpoint reads it yet.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `bigint` | no | none | Primary key (identity). |
| `task_id` | `uuid` | no | none | The task. |
| `from_status` | `text` | yes | none | Status before; NULL for the creation. |
| `to_status` | `text` | no | none | Status after. |
| `changed_at` | `timestamptz` | no | `now()` | When. |
| `changed_by` | `text` | yes | none | Name of who changed it. |

**Constraints and indexes.**

- `CHECK` on both statuses; `ON DELETE CASCADE` from `tasks`; an index on the task for its history.

**Lifecycle.** Append only.

**Code.** Written by `record_status`.

### `cerebro_planner.task_ranks` {#task_ranks}

The order each person gives their own "My tasks" columns. It never changes a task.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `user_id` | `uuid` | no | none | Whose order it is. Tokens of no user share the nil UUID. |
| `task_id` | `uuid` | no | none | The task. |
| `position` | `integer` | no | none | Place among that person's tasks. |

**Constraints and indexes.**

- Primary key `(user_id, task_id)`; `ON DELETE CASCADE` from `tasks`; an index on the task.

**Lifecycle.** Renumbered each time a task is placed.

**Code.** `api.py` (`rank_task`, `list_tasks`).

### `cerebro_planner.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
