# Esquema del calendario {#data-calendar}

Propiedad de `cerebro-calendar`. Migraciones: `packages/cerebro-calendar/db/migrations/` (`001`), aplicadas por `cerebro_calendar.db.apply_migrations`.

## Diagrama {#diagram}

```mermaid
erDiagram
  calendars ||--o{ events : "contiene"
  calendars {
    uuid id PK
    text name
    text color
    text kind
    boolean is_default
    text created_by
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
    text source_url_enc
    text source_host
    integer refresh_minutes
    timestamptz last_sync_at
    timestamptz last_attempt_at
    text sync_error
    timestamptz next_sync_at
    timestamptz syncing_until
    text etag
    text last_modified
  }
  events {
    uuid id PK
    uuid calendar_id FK
    text uid
    text recurrence_id
    text title
    text description
    text location
    boolean all_day
    timestamptz start_at
    timestamptz end_at
    date start_date
    date end_date
    text timezone
    text rrule
    text_array exdates
    integer_array reminder_minutes
    text color
    boolean cancelled
    timestamptz span_start
    timestamptz span_end
    text created_by
    uuid created_by_user_id
    timestamptz created_at
    timestamptz updated_at
  }
  feeds {
    uuid user_id PK
    text token_hash UK
    text token_enc
    text_array sources
    boolean include_others
    timestamptz created_at
    timestamptz rotated_at
  }
```

Todos los esquemas tienen además `schema_migrations` (más abajo). El diagrama la omite.

## Fechas de otros módulos {#published-dates}

El calendario no lee las tablas de otros módulos: llama a `cerebro_planner.calendar_dates` y `cerebro_hooks.calendar_schedules`, funciones SQL que cada módulo publica en sus migraciones y que aplican sus propias reglas de acceso a quien consulta. Si no existen, el calendario funciona sin esas fechas.

## Tablas {#tables}

### `cerebro_calendar.calendars` {#calendars}

Un calendario de una persona: local, o una suscripción importada.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `name` | `text` | no | ninguno | Nombre visible. |
| `color` | `text` | no | ninguno | `#rrggbb`. |
| `kind` | `text` | no | `'local'` | `local` o `ics` (una suscripción importada). |
| `is_default` | `boolean` | no | `false` | El "My events" incorporado de una persona. |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor. |
| `created_by_user_id` | `uuid` | sí | ninguno | La persona a quien pertenece (sin FK). |
| `created_at` | `timestamptz` | no | `now()` | Fecha de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Última edición. |
| `source_url_enc` | `text` | sí | ninguno | Importado: la dirección, cifrada. |
| `source_host` | `text` | sí | ninguno | Importado: su servidor, para mostrarlo. |
| `refresh_minutes` | `integer` | no | `60` | Importado: cada cuánto se lee, de 15 a 1440. |
| `last_sync_at` | `timestamptz` | sí | ninguno | Última lectura correcta. |
| `last_attempt_at` | `timestamptz` | sí | ninguno | Último intento de lectura. |
| `sync_error` | `text` | sí | ninguno | Por qué falló la última lectura, o qué dejó fuera. |
| `next_sync_at` | `timestamptz` | sí | ninguno | Cuándo toca. |
| `syncing_until` | `timestamptz` | sí | ninguno | Marcado mientras hay una lectura en curso. |
| `etag` | `text` | sí | ninguno | Se devuelve al origen para omitir archivos sin cambios. |
| `last_modified` | `text` | sí | ninguno | Lo mismo, por fecha. |

**Restricciones e índices.** `CHECK` en `color`, `kind`, `refresh_minutes`; solo un calendario importado tiene dirección. Un calendario predeterminado por persona (`calendars_default_idx`).

### `cerebro_calendar.events` {#events}

Un evento o una serie, local o importado.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `calendar_id` | `uuid` | no | ninguno | Su calendario; decide quién lo lee y lo cambia. |
| `uid` | `text` | no | ninguno | UID de iCalendar. |
| `recurrence_id` | `text` | no | `''` | Qué repetición de una serie sustituye esta fila; vacío en los demás casos. |
| `title` | `text` | no | ninguno | Título. |
| `description` | `text` | sí | ninguno | Detalles. |
| `location` | `text` | sí | ninguno | Lugar. |
| `all_day` | `boolean` | no | ninguno | Días completos, o con hora. |
| `start_at` | `timestamptz` | sí | ninguno | Con hora: inicio. |
| `end_at` | `timestamptz` | sí | ninguno | Con hora: fin. |
| `start_date` | `date` | sí | ninguno | Día completo: primer día. |
| `end_date` | `date` | sí | ninguno | Día completo: último día, incluido. |
| `timezone` | `text` | no | `'UTC'` | Zona IANA en la que se escribió. |
| `rrule` | `text` | sí | ninguno | Regla de repetición. |
| `exdates` | `text[]` | no | `'{}'` | Repeticiones excluidas. |
| `reminder_minutes` | `integer[]` | no | `'{}'` | Recordatorios, minutos antes. |
| `color` | `text` | sí | ninguno | Color propio; el del calendario si es NULL. |
| `cancelled` | `boolean` | no | `false` | Importado: cancelado en el origen. |
| `span_start` | `timestamptz` | no | ninguno | Límite inferior para buscar las filas de un intervalo. |
| `span_end` | `timestamptz` | sí | ninguno | Límite superior; NULL en una serie. |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor. |
| `created_by_user_id` | `uuid` | sí | ninguno | Quién lo añadió (sin FK). |
| `created_at` | `timestamptz` | no | `now()` | Fecha de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio. |

**Restricciones e índices.** `UNIQUE (calendar_id, uid, recurrence_id)`. O instantes o fechas, según `all_day`. Se elimina con su calendario.

### `cerebro_calendar.feeds` {#feeds}

El enlace de suscripción de una persona.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `user_id` | `uuid` | no | ninguno | Dueño del enlace; uno por persona. |
| `token_hash` | `text` | no | ninguno | SHA-256 del secreto, para encontrarlo. |
| `token_enc` | `text` | no | ninguno | El secreto, cifrado, para que su dueño pueda volver a leer el enlace. |
| `sources` | `text[]` | no | ninguno | Qué incluye. |
| `include_others` | `boolean` | no | `false` | También lo que es de otros y el dueño puede leer. |
| `created_at` | `timestamptz` | no | `now()` | Fecha de creación. |
| `rotated_at` | `timestamptz` | sí | ninguno | Última vez que se sustituyó el enlace. |

**Restricciones e índices.** `UNIQUE (token_hash)`.

### `cerebro_calendar.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
