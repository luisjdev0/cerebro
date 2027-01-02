# Esquema del calendario {#data-calendar}

Propiedad de `cerebro-calendar`. Migraciones: `packages/cerebro-calendar/db/migrations/` (`001` a `004`), aplicadas por `cerebro_calendar.db.apply_migrations`.

## Diagrama {#diagram}

```mermaid
erDiagram
  connections ||--o{ calendars : "aporta"
  calendars ||--o{ deletions : "tiene pendientes"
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
    uuid connection_id FK
    text remote_id
    text sync_mode
    boolean remote_writable
    text sync_token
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
    text remote_id
    text remote_etag
    text remote_ref
    jsonb remote_base
    text remote_raw
    text read_only_reason
    boolean dirty
    timestamptz local_changed_at
  }
  feeds {
    uuid user_id PK
    text token_hash UK
    text token_enc
    text_array sources
    timestamptz created_at
    timestamptz rotated_at
  }
  integrations {
    text provider PK
    text client_id
    text tenant
    text credential_type
    text secret_enc
    date secret_expires_on
    text private_key_enc
    text certificate_pem
    date certificate_expires_on
    text next_private_key_enc
    text next_certificate_pem
    date next_certificate_expires_on
    timestamptz updated_at
    text updated_by
  }
  calendars ||--o| dav_collections : "cuenta revisiones en"
  calendars ||--o{ dav_resources : "se ve como"
  dav_collections {
    uuid calendar_id PK,FK
    bigint rev
  }
  dav_resources {
    uuid calendar_id PK,FK
    text name PK
    text uid
    text ics_uid
    bigint rev
    boolean deleted
    text raw
    jsonb base
  }
  connections {
    uuid id PK
    uuid user_id
    text provider
    text account
    text server_host
    text credentials_enc
    text status
    text error
    timestamptz created_at
    timestamptz updated_at
  }
  oauth_states {
    text state_hash PK
    uuid user_id
    text provider
    text verifier_enc
    text redirect_uri
    timestamptz expires_at
  }
  deletions {
    uuid calendar_id PK
    text remote_id PK
    text etag
    timestamptz deleted_at
  }
```

Todos los esquemas tienen además `schema_migrations` (más abajo). El diagrama la omite.

## Fechas de otros módulos {#published-dates}

El calendario no lee las tablas de otros módulos: llama a `cerebro_planner.calendar_dates` y `cerebro_hooks.calendar_schedules`, funciones SQL que cada módulo publica en sus migraciones y que aplican sus propias reglas de acceso a quien consulta. Si no existen, el calendario funciona sin esas fechas.

## Tablas {#tables}

### `cerebro_calendar.calendars` {#calendars}

Un calendario de una persona: local, una suscripción importada o uno de una cuenta conectada.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `name` | `text` | no | ninguno | Nombre visible. |
| `color` | `text` | no | ninguno | `#rrggbb`. |
| `kind` | `text` | no | `'local'` | `local`, `ics` (una suscripción importada), `google`, `microsoft` o `caldav`. |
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
| `connection_id` | `uuid` | sí | ninguno | Conectado: la cuenta de la que procede. |
| `remote_id` | `text` | sí | ninguno | Conectado: el calendario en el proveedor. |
| `sync_mode` | `text` | sí | ninguno | Conectado: `two_way` (doble vía) o `read_only` (solo lectura). |
| `remote_writable` | `boolean` | no | `false` | Conectado: si la cuenta puede escribirlo en el proveedor. |
| `sync_token` | `text` | sí | ninguno | Conectado: desde dónde sigue la próxima lectura, cuando el proveedor lo ofrece. |

**Restricciones e índices.** `CHECK` en `color`, `kind`, `refresh_minutes`, `sync_mode`; solo un calendario importado tiene dirección, y uno conectado tiene su cuenta, `remote_id` y `sync_mode`. Una fila por cuenta y calendario remoto (`calendars_remote_idx`). Se elimina con su cuenta. Un calendario predeterminado por persona (`calendars_default_idx`).

### `cerebro_calendar.events` {#events}

Un evento o una serie: local, importado o conectado.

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
| `remote_id` | `text` | sí | ninguno | Su identificador en el proveedor; NULL mientras no está allí. |
| `remote_etag` | `text` | sí | ninguno | La última versión vista, para no sobrescribir un cambio hecho entretanto. |
| `remote_ref` | `text` | sí | ninguno | Identificador enviado al crearlo, para que un reintento no lo duplique. |
| `remote_base` | `jsonb` | sí | ninguno | Los campos tal como se vieron por última vez en el proveedor. |
| `remote_raw` | `text` | sí | ninguno | El recurso tal como lo dio el proveedor, para conservar lo que cerebro no representa. |
| `read_only_reason` | `text` | sí | ninguno | Por qué no se puede cambiar aquí: `recurrence`, `exceptions`, `guests`, `not_organizer`, `online_meeting`, `special` o `too_long`. |
| `dirty` | `boolean` | no | `false` | Tiene un cambio que aún no se ha enviado al proveedor. |
| `local_changed_at` | `timestamptz` | sí | ninguno | Cuándo se hizo ese cambio; en un conflicto gana el cambio más reciente. |

**Restricciones e índices.** `UNIQUE (calendar_id, uid, recurrence_id)`. O instantes o fechas, según `all_day`. Se elimina con su calendario.

### `cerebro_calendar.feeds` {#feeds}

El enlace de suscripción de una persona.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `user_id` | `uuid` | no | ninguno | Dueño del enlace; uno por persona. |
| `token_hash` | `text` | no | ninguno | SHA-256 del secreto, para encontrarlo. |
| `token_enc` | `text` | no | ninguno | El secreto, cifrado, para que su dueño pueda volver a leer el enlace. |
| `sources` | `text[]` | no | ninguno | Qué incluye. |
| `created_at` | `timestamptz` | no | `now()` | Fecha de creación. |
| `rotated_at` | `timestamptz` | sí | ninguno | Última vez que se sustituyó el enlace. |

**Restricciones e índices.** `UNIQUE (token_hash)`.

### `cerebro_calendar.integrations` {#integrations}

Lo que un administrador configuró para Google o Microsoft.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `provider` | `text` | no | ninguno | `google` o `microsoft`. Clave primaria. |
| `client_id` | `text` | no | ninguno | Id de cliente o de aplicación. |
| `tenant` | `text` | sí | ninguno | Microsoft: qué cuentas pueden iniciar sesión. |
| `credential_type` | `text` | no | ninguno | `secret` o `certificate`. |
| `secret_enc` | `text` | sí | ninguno | Secreto de cliente, cifrado. |
| `secret_expires_on` | `date` | sí | ninguno | Cuándo caduca el secreto, si el administrador lo indicó. |
| `private_key_enc` | `text` | sí | ninguno | Clave privada del certificado en uso, cifrada. |
| `certificate_pem` | `text` | sí | ninguno | Certificado público en uso. |
| `certificate_expires_on` | `date` | sí | ninguno | Cuándo caduca. |
| `next_private_key_enc` | `text` | sí | ninguno | Clave privada del certificado pendiente de activar, cifrada. |
| `next_certificate_pem` | `text` | sí | ninguno | Certificado público pendiente de activar. |
| `next_certificate_expires_on` | `date` | sí | ninguno | Cuándo caduca ese. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio. |
| `updated_by` | `text` | sí | ninguno | Nombre de quien lo hizo. |

**Restricciones e índices.** `CHECK` en `provider` y `credential_type`.

### `cerebro_calendar.connections` {#connections}

Una cuenta de una persona en un proveedor.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `user_id` | `uuid` | no | ninguno | La persona a quien pertenece (sin FK). |
| `provider` | `text` | no | ninguno | `google`, `microsoft` o `caldav`. |
| `account` | `text` | no | ninguno | Dirección o usuario de la cuenta. |
| `server_host` | `text` | sí | ninguno | CalDAV: el servidor, para mostrarlo. |
| `credentials_enc` | `text` | no | ninguno | Tokens, o dirección y contraseña de aplicación de CalDAV, cifrados. |
| `status` | `text` | no | `'ok'` | `ok`, o `reauth` cuando hay que volver a conectarla. |
| `error` | `text` | sí | ninguno | Por qué hay que volver a conectarla. |
| `created_at` | `timestamptz` | no | `now()` | Cuándo se conectó. |
| `updated_at` | `timestamptz` | no | `now()` | Última renovación de la credencial. |

**Restricciones e índices.** Una fila por persona, proveedor, cuenta y servidor (`connections_account_idx`).

### `cerebro_calendar.oauth_states` {#oauth_states}

Un inicio de sesión empezado y sin terminar. Un solo uso, diez minutos.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `state_hash` | `text` | no | ninguno | SHA-256 del `state`. Clave primaria. |
| `user_id` | `uuid` | no | ninguno | Quién lo empezó; solo esa persona puede terminarlo. |
| `provider` | `text` | no | ninguno | `google` o `microsoft`. |
| `verifier_enc` | `text` | no | ninguno | Verificador PKCE, cifrado. |
| `redirect_uri` | `text` | no | ninguno | Dirección de retorno usada. |
| `expires_at` | `timestamptz` | no | ninguno | Hasta cuándo sirve. |

**Restricciones e índices.** `CHECK` en `provider`.

### `cerebro_calendar.deletions` {#deletions}

Eventos eliminados aquí que el proveedor aún tiene. Solo una eliminación explícita escribe una fila.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `calendar_id` | `uuid` | no | ninguno | Su calendario. |
| `remote_id` | `text` | no | ninguno | El evento en el proveedor. |
| `etag` | `text` | sí | ninguno | La versión que se eliminó. |
| `deleted_at` | `timestamptz` | no | `now()` | Cuándo. |

**Restricciones e índices.** `PRIMARY KEY (calendar_id, remote_id)`. Se elimina con su calendario.

### `cerebro_calendar.dav_collections` {#dav_collections}

El contador de revisiones de cada calendario, que es su token de sincronización CalDAV.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `calendar_id` | `uuid` | no | ninguno | El calendario. |
| `rev` | `bigint` | no | ninguno | Última revisión dada. |

**Restricciones e índices.** `PRIMARY KEY (calendar_id)`. Se elimina con su calendario.

### `cerebro_calendar.dav_resources` {#dav_resources}

Lo que ve un [dispositivo](/docs/concepts/calendar#devices): un objeto `.ics` por evento o serie, es decir por `(calendar_id, uid)` de `events`. Un disparador sobre `events` (diferido al commit) lo mantiene al día escriba quien escriba, y deja una marca cuando el evento desaparece, para que los dispositivos se enteren del borrado.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `calendar_id` | `uuid` | no | ninguno | Su calendario. |
| `name` | `text` | no | ninguno | Último tramo de su dirección. |
| `uid` | `text` | no | ninguno | `events.uid` de sus filas. |
| `ics_uid` | `text` | no | ninguno | El `UID` que ven los dispositivos; se conserva cuando un proveedor renombra el evento. |
| `rev` | `bigint` | no | ninguno | Revisión de su último cambio, también su ETag. |
| `deleted` | `boolean` | no | `false` | Una marca de borrado. |
| `raw` | `text` | sí | ninguno | El objeto tal como lo envió un dispositivo por última vez. |
| `base` | `jsonb` | sí | ninguno | Los campos de sus filas al guardar `raw`: mientras coincidan, `raw` se sirve tal cual. |

**Restricciones e índices.** `PRIMARY KEY (calendar_id, name)`; un objeto vivo por `(calendar_id, uid)`; `(calendar_id, rev)` para las lecturas incrementales. Se elimina con su calendario. Las marcas de borrado no se depuran.

**Código.** `dav/`, y las funciones de `004_caldav.sql`.

### `cerebro_calendar.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Valor por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
