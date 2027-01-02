# Esquema de programaciones {#data-hooks}

Propiedad de `cerebro-hooks`. Migraciones: `packages/cerebro-hooks/db/migrations/` (`001` y `002`), aplicadas por `cerebro_hooks.db.apply_migrations`.

## Diagrama {#diagram}

```mermaid
erDiagram
  hooks ||--o{ runs : "tiene"
  scripts ||--o{ hooks : "lo usan"
  hooks {
    uuid id PK
    text name UK
    text description
    text kind
    boolean enabled
    timestamptz run_at
    text cron
    text timezone
    timestamptz next_run_at
    integer timeout_seconds
    text method
    text url
    jsonb headers
    text body
    integer retries
    text command
    uuid script_id FK
    text_array script_args
    text created_by
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
  }
  runs {
    uuid id PK
    uuid hook_id FK
    text trigger
    timestamptz scheduled_for
    text status
    timestamptz started_at
    timestamptz heartbeat_at
    timestamptz finished_at
    integer attempts
    integer http_status
    integer exit_code
    text output
    text error
  }
  scripts {
    uuid id PK
    text name UK
    text content
    integer size_bytes
    text created_by
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
  }
```

Cada esquema tiene además `schema_migrations` (abajo). El diagrama la omite.

## Tablas {#tables}

### `cerebro_hooks.hooks` {#hooks}

Un webhook o comando programado.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `name` | `text` | no | ninguno | Nombre único. |
| `description` | `text` | sí | ninguno | Para qué es. |
| `kind` | `text` | no | ninguno | `webhook` o `command`. |
| `enabled` | `boolean` | no | `true` | La programación está activa. |
| `run_at` | `timestamptz` | sí | ninguno | Fecha de una programación de una sola vez. |
| `cron` | `text` | sí | ninguno | Expresión de una programación repetida. |
| `timezone` | `text` | no | `'UTC'` | Zona horaria IANA de la programación. |
| `next_run_at` | `timestamptz` | sí | ninguno | Cuándo toca; NULL si está deshabilitado o terminado. |
| `timeout_seconds` | `integer` | no | ninguno | Tiempo límite de una ejecución. |
| `method` | `text` | sí | ninguno | Webhook: método HTTP. |
| `url` | `text` | sí | ninguno | Webhook: URL. |
| `headers` | `jsonb` | no | `'[]'` | Webhook: `name`, `value` y `secret` de cada cabecera; los valores secretos van cifrados. |
| `body` | `text` | sí | ninguno | Webhook: cuerpo de la petición. |
| `retries` | `integer` | no | `0` | Webhook: intentos adicionales, de 0 a 3. |
| `command` | `text` | sí | ninguno | Comando: una línea de comandos. |
| `script_id` | `uuid` | sí | ninguno | Comando: el script que ejecuta. |
| `script_args` | `text[]` | no | `'{}'` | Comando: argumentos del script. |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor. |
| `created_by_user_id` | `uuid` | sí | ninguno | Creador (sin FK). |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Última edición. |

**Restricciones e índices.**

- `UNIQUE (name)`. `CHECK` sobre `kind` y `retries`.
- Exactamente uno de `run_at` y `cron`. Un webhook tiene `method` y `url`; un comando tiene exactamente uno de `command` y `script_id`.
- `script_id` referencia `scripts`, así que no se puede eliminar un script en uso. `hooks_due_idx`, sobre `next_run_at` de los habilitados.

**Ciclo de vida.** El planificador reclama una programación que toca con `FOR UPDATE SKIP LOCKED` y mueve `next_run_at` en la misma transacción; una programación de una sola vez se deshabilita entonces.

**Código.** `api.py` (`create_app`, `definition`), `scheduler.py`, `cron.py`, `secretbox.py`.

### `cerebro_hooks.runs` {#runs}

El historial de cada programación.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `hook_id` | `uuid` | no | ninguno | La programación. |
| `trigger` | `text` | no | ninguno | `schedule` o `manual`. |
| `scheduled_for` | `timestamptz` | sí | ninguno | Hora a la que tocaba; NULL en una ejecución manual. |
| `status` | `text` | no | `'running'` | `running`, `success` o `failed`. |
| `started_at` | `timestamptz` | no | `now()` | Inicio. |
| `heartbeat_at` | `timestamptz` | no | `now()` | Última señal de vida del proceso que la ejecuta. |
| `finished_at` | `timestamptz` | sí | ninguno | Fin. |
| `attempts` | `integer` | no | `0` | Peticiones o trabajos enviados. |
| `http_status` | `integer` | sí | ninguno | Webhook: estado de la respuesta. |
| `exit_code` | `integer` | sí | ninguno | Comando: código de salida. |
| `output` | `text` | sí | ninguno | Respuesta o salida, recortada. |
| `error` | `text` | sí | ninguno | Por qué falló. |

**Restricciones e índices.**

- `CHECK` sobre `trigger` y `status`; `ON DELETE CASCADE` desde `hooks`.
- `runs_one_running_idx`, único por `hook_id` entre las que están en curso: una programación nunca se ejecuta dos veces a la vez. `runs_hook_started_idx` para el historial.

**Ciclo de vida.** Se crea como `running`; una ejecución cuya señal de vida se detiene queda `failed`. De cada programación solo se guardan las últimas `HOOKS_KEEP_RUNS`.

**Código.** `scheduler.py`, `execute.py`.

### `cerebro_hooks.scripts` {#scripts}

Los scripts de shell subidos para las programaciones de comando.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `name` | `text` | no | ninguno | Nombre de archivo único terminado en `.sh`. |
| `content` | `text` | no | ninguno | El script. |
| `size_bytes` | `integer` | no | ninguno | Su tamaño. |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor. |
| `created_by_user_id` | `uuid` | sí | ninguno | Creador (sin FK). |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último reemplazo. |

**Restricciones e índices.**

- `UNIQUE (name)`.

**Ciclo de vida.** Se suben, reemplazan y eliminan por la API; como máximo 64 KiB.

**Código.** `api.py`.

### `cerebro_hooks.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
