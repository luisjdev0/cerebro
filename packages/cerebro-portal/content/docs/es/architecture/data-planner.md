# Esquema del planner {#data-planner}

Pertenece a `cerebro-planner`. Migraciones: `packages/cerebro-planner/db/migrations/` (`001` a `006`), aplicadas por `cerebro_planner.db.apply_migrations`.

## Diagrama {#diagram}

```mermaid
erDiagram
  projects ||--o{ stages : "tiene"
  projects ||--o{ tasks : "tiene"
  stages ||--o{ tasks : "agrupa"
  tasks ||--o{ task_ranks : "personal order"
  projects ||--o{ project_ranks : "orden personal"
  tasks ||--o{ task_status_history : "cambios de estado"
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

Cada esquema tiene además `schema_migrations` (abajo). El diagrama la omite.

## Tablas {#tables}

### `cerebro_planner.project_ranks` {#project_ranks}

El orden que cada persona da a su lista de proyectos. No modifica ningún proyecto.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `user_id` | `uuid` | no | ninguno | De quién es el orden. Los tokens sin usuario comparten el UUID nulo. |
| `project_id` | `uuid` | no | ninguno | El proyecto. |
| `position` | `integer` | no | ninguno | Lugar en la lista de esa persona. |

**Restricciones e índices.**

- Clave primaria `(user_id, project_id)`; `ON DELETE CASCADE` desde `projects`; un índice por proyecto.

**Ciclo de vida.** Se renumera cada vez que se coloca un proyecto.

**Código.** `api.py` (`rank_project`, `list_projects`).

### `cerebro_planner.projects` {#projects}

Un proyecto: el contenedor de etapas y tareas.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `slug` | `text` | no | ninguno | Dirección del proyecto; también es lo que nombran los alcances de tokens y grupos. No se puede cambiar. |
| `name` | `text` | no | ninguno | Nombre visible. |
| `description` | `text` | sí | ninguno | De qué trata el proyecto. |
| `target_date` | `date` | sí | ninguno | Cuándo debería estar terminado. |
| `memory_context` | `text` | sí | ninguno | Slug del contexto de memoria del proyecto: el propio o un enlace a uno existente. |
| `docs_category` | `text` | sí | ninguno | Slug de la categoría de documentos: la propia o un enlace. |
| `owns_memory_context` | `boolean` | no | `false` | El contexto se creó para el proyecto y se archiva y elimina con él. |
| `owns_docs_category` | `boolean` | no | `false` | Lo mismo, para la categoría. |
| `created_by_user_id` | `uuid` | sí | ninguno | Creador (sin FK). Solo él o un administrador cambian el proyecto. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio de sus propios campos. |
| `archived_at` | `timestamptz` | sí | ninguno | Se fija al archivar el proyecto; NULL = no. |
| `status` | `text` | no | `'active'` | `active`, `paused`, `done` o `cancelled`; informativo. |

**Restricciones e índices.**

- `UNIQUE (slug)`.

**Ciclo de vida.** Crear el proyecto crea su contexto y su categoría. Archivar fija `archived_at`: el proyecto y sus tareas salen de los listados, no se crea ni edita nada en él, y su contexto y categoría propios se archivan. Eliminar arrastra etapas, tareas e historial, y también el contexto y la categoría propios con todo su contenido; exige `force` mientras haya tareas, recuerdos o documentos.

**Código.** `api.py` (`create_project`, `update_project`, `set_archived`, `delete_project`, `list_projects`), `spaces.py`.

### `cerebro_planner.stages` {#stages}

Los pasos ordenados de un proyecto. El estado de una etapa se deriva de sus tareas y nunca se guarda.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `project_id` | `uuid` | no | ninguno | Proyecto. |
| `name` | `text` | no | ninguno | Nombre, único en el proyecto sin distinguir mayúsculas. |
| `position` | `integer` | no | ninguno | Lugar entre las etapas, desde 0. |
| `start_date` | `date` | sí | ninguno | Inicio planeado. |
| `target_date` | `date` | sí | ninguno | Cuándo debería estar terminada. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio. |

**Restricciones e índices.**

- `UNIQUE (project_id, id)`, para que una tarea pueda exigir una etapa de su propio proyecto. `stages_name_idx`, único sobre `(project_id, lower(name))`. `CHECK (start_date <= target_date)`. `ON DELETE CASCADE` desde `projects`.

**Ciclo de vida.** Las agrega, renombra, reordena y elimina el creador del proyecto o un administrador; las posiciones se renumeran tras cada cambio.

**Código.** `api.py` (`add_stage`, `update_stage`, `delete_stage`, `order_stages`, `stage_rows`).

### `cerebro_planner.tasks` {#tasks}

Una unidad de trabajo, en una etapa y en una columna del tablero.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `project_id` | `uuid` | no | ninguno | Proyecto. |
| `stage_id` | `uuid` | no | ninguno | Etapa de ese proyecto. |
| `title` | `text` | no | ninguno | Qué hay que hacer. |
| `description` | `text` | sí | ninguno | Detalles, en Markdown. |
| `status` | `text` | no | `'pending'` | `pending`, `in_progress`, `blocked` o `done`. |
| `blocked_reason` | `text` | sí | ninguno | Por qué está bloqueada; solo mientras lo está. |
| `start_date` | `date` | sí | ninguno | Inicio planeado. |
| `due_date` | `date` | sí | ninguno | Fecha límite. |
| `position` | `integer` | no | ninguno | Orden dentro de su columna (proyecto y estado). |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor. |
| `owner_user_id` | `uuid` | sí | ninguno | Propietario (sin FK); NULL = solo quien no tiene restricciones, o un proyecto compartido. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio. |
| `started_at` | `timestamptz` | sí | ninguno | Primera vez que salió de `pending`; se borra si vuelve. No se fija al pasar directo de `pending` a `done`. |
| `completed_at` | `timestamptz` | sí | ninguno | Cuándo pasó a `done`; se borra al reabrirla. |
| `start_time` | `time without time zone` | sí | ninguno | Hora de inicio planeada; NULL = todo el día. |
| `due_time` | `time without time zone` | sí | ninguno | Hora límite; NULL = todo el día. |
| `timezone` | `text` | sí | ninguno | Zona IANA de las dos horas; solo hay valor cuando hay alguna. |

**Restricciones e índices.**

- `CHECK` sobre `status`; `CHECK (start_date <= due_date)`; horas: Una hora exige su fecha y `timezone`, y en un mismo día `start_time <= due_time`; `blocked_reason` solo con `blocked`. `FOREIGN KEY (project_id, stage_id)` hacia `stages`, `ON DELETE CASCADE`, igual que desde `projects`.
- `tasks_column_idx` para el tablero, `tasks_stage_idx`, `tasks_owner_idx` y `tasks_due_idx`, parcial sobre `due_date` no nula.

**Ciclo de vida.** Se crea al final de su proyecto; `position` es un solo orden por proyecto, que un cambio de estado conserva. Eliminarla es definitivo.

**Código.** `api.py` (`create_task`, `update_task`, `move_task`, `delete_task`, `list_tasks`, `record_status`).

### `cerebro_planner.task_status_history` {#task_status_history}

Cada estado que ha tenido una tarea, para poder calcular indicadores en el tiempo más adelante. Ningún endpoint la lee todavía.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `bigint` | no | ninguno | Clave primaria (identidad). |
| `task_id` | `uuid` | no | ninguno | La tarea. |
| `from_status` | `text` | sí | ninguno | Estado anterior; NULL en la creación. |
| `to_status` | `text` | no | ninguno | Estado nuevo. |
| `changed_at` | `timestamptz` | no | `now()` | Cuándo. |
| `changed_by` | `text` | sí | ninguno | Nombre de quien lo cambió. |

**Restricciones e índices.**

- `CHECK` sobre ambos estados; `ON DELETE CASCADE` desde `tasks`; un índice por tarea para su historial.

**Ciclo de vida.** Solo se agregan filas.

**Código.** La escribe `record_status`.

### `cerebro_planner.task_ranks` {#task_ranks}

El orden que cada persona da a sus columnas de «Mis tareas». No modifica ninguna tarea.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `user_id` | `uuid` | no | ninguno | De quién es el orden. Los tokens sin usuario comparten el UUID nulo. |
| `task_id` | `uuid` | no | ninguno | La tarea. |
| `position` | `integer` | no | ninguno | Lugar entre las tareas de esa persona. |

**Restricciones e índices.**

- Clave primaria `(user_id, task_id)`; `ON DELETE CASCADE` desde `tasks`; un índice por tarea.

**Ciclo de vida.** Se renumera cada vez que se coloca una tarea.

**Código.** `api.py` (`rank_task`, `list_tasks`).

### `cerebro_planner.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
