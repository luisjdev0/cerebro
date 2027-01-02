# Esquema de flujos {#data-flows}

Pertenece a `cerebro-flows`. Migraciones: `packages/cerebro-flows/db/migrations/` (de `001` a `008`), aplicadas por `cerebro_flows.db.apply_migrations`. El paso actual de una ejecución no está aquí sino en [Redis](/docs/architecture/data-model#redis).

## Diagrama {#diagram}

```mermaid
erDiagram
  flow_categories ||--o{ flow_definitions : "contiene"
  flow_definitions ||--o{ flow_definition_versions : "versiones"
  flow_definitions ||--o{ flow_runs : "ejecuciones"
  flow_runs ||--o{ flow_run_events : "historial"
  flow_definition_versions |o..o{ flow_runs : "definition_version, sin FK"
  flow_categories {
    uuid id PK
    text slug UK
    text code UK
    text name
    text description
    timestamptz created_at
    timestamptz updated_at
    uuid created_by_user_id
    timestamptz archived_at
  }
  flow_definitions {
    uuid id PK
    uuid category_id FK
    text code UK
    text name
    text description
    text status
    integer current_version
    text created_by
    timestamptz created_at
    timestamptz updated_at
    uuid owner_user_id
  }
  flow_definition_versions {
    uuid id PK
    uuid definition_id FK
    integer version_number
    text yaml_content
    timestamptz created_at
  }
  flow_runs {
    uuid run_id PK
    uuid definition_id FK
    integer definition_version
    text status
    timestamptz started_at
    timestamptz completed_at
  }
  flow_run_events {
    uuid id PK
    uuid run_id FK
    text event_type
    text step_id
    jsonb payload
    timestamptz created_at
    bigint seq
  }
  transfer_links {
    text token_hash PK
    text caller_hash
    text action
    jsonb params
    timestamptz expires_at
    timestamptz created_at
  }
```

Cada esquema tiene además `schema_migrations` (abajo). El diagrama la omite, igual que las tablas sin uso. Las líneas continuas son claves foráneas; las punteadas, referencias que la aplicación mantiene sin una.

## Tablas {#tables}

### `cerebro_flows.flow_categories` {#flow_categories}

Agrupa flujos y da el prefijo a sus códigos.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `slug` | `text` | no | ninguno | Lo que nombran los alcances de tokens y grupos. |
| `code` | `text` | no | ninguno | Prefijo de los códigos, guardado en mayúsculas. |
| `name` | `text` | no | ninguno | Nombre visible. |
| `description` | `text` | sí | ninguno | Qué va dentro. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio. |
| `created_by_user_id` | `uuid` | sí | ninguno | Creador (sin FK). Solo él o un admin la cambian. |
| `archived_at` | `timestamptz` | sí | ninguno | Fecha en que se archivó la categoría; NULL = no está archivada. |

**Restricciones e índices.**

- `UNIQUE (slug)` y `UNIQUE (code)`.

**Ciclo de vida.** Borrar es de admins y arrastra definiciones, versiones, ejecuciones y eventos. Archivar pone `archived_at`: la categoría y sus flujos salen de las listas y no se crea, edita ni inicia ningún flujo en ella. Un flujo suelto se archiva con `flow_definitions.status`.

**Código.** `api.py` (`/categories`).

### `cerebro_flows.flow_definitions` {#flow_definitions}

Un flujo. Su contenido está en la tabla de versiones.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `category_id` | `uuid` | no | ninguno | Categoría. |
| `code` | `text` | no | ninguno | Identificador público, como `OPS-1`: código de categoría y número siguiente. |
| `name` | `text` | no | ninguno | Sale de `metadata.name` del YAML. |
| `description` | `text` | sí | ninguno | Sale de `metadata.description`. |
| `status` | `text` | no | `'active'` | `active` o `archived`; lo fijan los endpoints de archivado. Un flujo archivado sale de las listas y no admite ejecuciones ni versiones nuevas. |
| `current_version` | `integer` | no | `1` | Versión que usarán las ejecuciones nuevas. |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Última versión nueva. |
| `owner_user_id` | `uuid` | sí | ninguno | Dueño (sin FK); gobierna el flujo y sus ejecuciones. |

**Restricciones e índices.**

- `UNIQUE (code)`; `flow_definitions_status_check`; `category_id` con `ON DELETE CASCADE`; `flow_definitions_category_id_idx`.

**Ciclo de vida.** Se crea en la versión 1 con la fila de la categoría bloqueada `FOR UPDATE`, para que dos creaciones no reciban el mismo código. Cada actualización añade una versión y mueve `current_version`.

**Código.** `api.py` (`create_flow`, `update_flow`, `delete_flow`); `engine.start_run`.

### `cerebro_flows.flow_definition_versions` {#flow_definition_versions}

El YAML de cada versión, que no se modifica.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `definition_id` | `uuid` | no | ninguno | El flujo. |
| `version_number` | `integer` | no | ninguno | 1, 2, 3… |
| `yaml_content` | `text` | no | ninguno | La definición tal como se escribió. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |

**Restricciones e índices.**

- `UNIQUE (definition_id, version_number)`; `ON DELETE CASCADE`; `flow_definition_versions_definition_id_idx`.

**Ciclo de vida.** Solo se añade.

**Código.** `create_flow`, `update_flow`; `engine._load_definition` la lee y analiza en cada paso.

### `cerebro_flows.flow_runs` {#flow_runs}

Una ejecución: qué versión y cómo terminó.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `run_id` | `uuid` | no | `gen_random_uuid()` | Clave primaria, también en la clave de Redis. |
| `definition_id` | `uuid` | no | ninguno | El flujo. |
| `definition_version` | `integer` | no | ninguno | Versión fijada al iniciar; editar el flujo no afecta a la ejecución. |
| `status` | `text` | no | `'in_progress'` | `in_progress`, `completed` o `aborted`. |
| `started_at` | `timestamptz` | no | `now()` | Inicio. |
| `completed_at` | `timestamptz` | sí | ninguno | Final, completada o abortada. |

**Restricciones e índices.**

- `flow_runs_status_check`; `definition_id` con `ON DELETE CASCADE`.

**Ciclo de vida.** `in_progress` → `completed` al entrar en un paso terminal; → `aborted` al abortar. Ambos son finales. Una ejecución cuya clave de Redis expiró queda `in_progress` para siempre; los listados la muestran como expirada.

**Código.** `engine.py`; `api.py` (`browse_runs`, `get_run`).

### `cerebro_flows.flow_run_events` {#flow_run_events}

El historial de una ejecución.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `run_id` | `uuid` | no | ninguno | La ejecución. |
| `event_type` | `text` | no | ninguno | `step_entered`, `decision_taken`, `checkpoint_approved`, `checkpoint_rejected`, `completed` o `aborted`. |
| `step_id` | `text` | sí | ninguno | Paso afectado. |
| `payload` | `jsonb` | sí | ninguno | JSON: la decisión tomada, o el motivo del rechazo o del aborto. |
| `created_at` | `timestamptz` | no | `now()` | Cuándo. |
| `seq` | `bigint` | no | secuencia | Orden global de inserción; `/logs` pagina con él. |

**Restricciones e índices.**

- `run_id` con `ON DELETE CASCADE`; `flow_run_events_run_id_idx` sobre `(run_id, created_at)` para una ejecución; `flow_run_events_seq_idx` sobre `seq DESC` para el registro global.

**Ciclo de vida.** Solo se añade.

**Código.** `engine._log_event`; `api.py` (`run_events`, `get_logs`).

### `cerebro_flows.transfer_links` {#transfer_links}

Enlaces temporales para exportar o importar una categoría sin el token de quien los pide.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `token_hash` | `text` | no | ninguno | Hash del secreto del enlace; el secreto no se guarda. Clave primaria. |
| `caller_hash` | `text` | no | ninguno | Hash del token que pidió el enlace; se vuelve a resolver al usarlo. |
| `action` | `text` | no | ninguno | `export` o `import`. |
| `params` | `jsonb` | no | ninguno | Opciones fijadas al crear el enlace. |
| `expires_at` | `timestamptz` | no | ninguno | Cuándo deja de servir (10 minutos después). |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |

**Restricciones e índices.**

- `PRIMARY KEY (token_hash)`; `CHECK` sobre `action`.

**Ciclo de vida.** La fila se borra al usar el enlace (sirve una vez). Las caducadas se borran al crear otro.

**Código.** `links.py`.

### `cerebro_flows.api_tokens` {#api_tokens}

Tabla heredada de antes de la autenticación unificada. Nada la lee ni la escribe.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `token_hash` | `text` | no | ninguno | Hash del token antiguo. |
| `name` | `text` | no | ninguno | Su nombre. |
| `scopes` | `text[]` | no | ninguno | `read`, `write`, `admin`. |
| `allowed_categories` | `text[]` | sí | ninguno | Antiguo límite de categorías. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `revoked_at` | `timestamptz` | sí | ninguno | Momento de revocación. |

**Restricciones e índices.**

- `CHECK` sobre `scopes`; `UNIQUE (token_hash)`; `api_tokens_active_name_idx`, `api_tokens_token_hash_active_idx`.

**Ciclo de vida.** Congelada.

**Código.** Ninguno.

### `cerebro_flows.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
