# Esquema de identidad {#data-access}

Pertenece a `cerebro-auth`, el único servicio que escribe aquí; `cerebro-memory`, `cerebro-docs`, `cerebro-flows`, `cerebro-planner`, `cerebro-hooks` y `cerebro-calendar` leen `api_tokens`, `users`, `user_groups` y `group_scopes` en cada petición con una consulta entre esquemas (usan el prefijo `cerebro_auth.`). Migraciones: `packages/cerebro-auth/db/migrations/` (de `001` a `014`), aplicadas por `cerebro_auth.db.apply_migrations`.

## Diagrama {#diagram}

```mermaid
erDiagram
  users |o--o{ api_tokens : "tiene tokens"
  users ||--o{ user_groups : "pertenece a"
  groups ||--o{ user_groups : "tiene miembros"
  groups ||--o| group_scopes : "concede"
  oauth_clients ||--o{ oauth_codes : "pidió"
  oauth_clients ||--o{ oauth_refresh_tokens : "conserva"
  users |o..o{ oauth_refresh_tokens : "por user_name, sin FK"
  api_tokens |o..o| oauth_refresh_tokens : "por hash, sin FK"
  users ||--o{ app_passwords : "tiene dispositivos"
  app_passwords {
    uuid id PK
    uuid user_id FK
    text name
    text password_hash UK
    boolean include_dates
    timestamptz created_at
    timestamptz last_used_at
    timestamptz revoked_at
  }
  users {
    uuid id PK
    text name UK
    text email
    text access_level
    text password_hash
    timestamptz created_at
    timestamptz revoked_at
    integer failed_attempts
    timestamptz locked_until
  }
  groups {
    uuid id PK
    text slug UK
    text name
    timestamptz created_at
  }
  user_groups {
    uuid user_id PK,FK
    uuid group_id PK,FK
  }
  group_scopes {
    uuid group_id PK,FK
    text_array allowed_modules
    jsonb module_scopes
  }
  api_tokens {
    uuid id PK
    text token_hash UK
    text name
    uuid user_id FK
    text_array scopes
    text access_level
    text_array allowed_modules
    jsonb module_scopes
    timestamptz created_at
    timestamptz revoked_at
    timestamptz expires_at
    timestamptz disabled_at
    text origin
  }
  oauth_clients {
    text client_id PK
    text client_name
    jsonb redirect_uris
    timestamptz created_at
  }
  oauth_codes {
    text code_hash PK
    text client_id FK
    text redirect_uri
    text code_challenge
    text user_name
    boolean is_master
    timestamptz expires_at
  }
  master_credentials {
    boolean singleton PK
    text name
    text password_hash
    timestamptz updated_at
  }
  oauth_used_refresh_tokens {
    text token_hash PK
    uuid connection_id
    text user_name
    boolean is_master
    timestamptz used_at
  }
  oauth_refresh_tokens {
    text token_hash PK
    text client_id FK
    text user_name
    boolean is_master
    timestamptz expires_at
    timestamptz created_at
    text session_token_hash
    uuid connection_id
  }
```

Cada esquema tiene además `schema_migrations` (abajo). El diagrama la omite, igual que las tablas sin uso. Las líneas continuas son claves foráneas; las punteadas, referencias que la aplicación mantiene sin una.

## Tablas {#tables}

### `cerebro_auth.users` {#users}

Una persona que puede ser dueña de contenido e iniciar sesión. El usuario maestro del entorno (`ADMIN_USER`) no tiene fila aquí.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. Los otros esquemas la guardan como `owner_user_id` y `created_by_user_id`, sin clave foránea. |
| `name` | `text` | no | ninguno | Nombre para iniciar sesión, único. También es lo que referencian las filas de OAuth. |
| `email` | `text` | sí | ninguno | Solo dato de contacto; no autentica. La unicidad la comprueba la aplicación bajo un bloqueo, no un índice. |
| `access_level` | `text` | no | `'user'` | `user`, `owner` o `admin`. Decide cómo se resuelven las dos compuertas de permisos. |
| `password_hash` | `text` | sí | ninguno | Hash argon2id. NULL = la cuenta no puede entrar con contraseña. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `revoked_at` | `timestamptz` | sí | ninguno | Con valor = cuenta desactivada: ninguno de sus tokens funciona. Es reversible. |
| `failed_attempts` | `integer` | no | `0` | Ya no se usa: los límites de inicio de sesión se guardan en memoria. |
| `locked_until` | `timestamptz` | sí | ninguno | Ya no se usa. |

**Restricciones e índices.**

- `CHECK access_level IN ('user','owner','admin')`; `UNIQUE (name)` (su índice sirve al inicio de sesión por nombre).
- Borrar una fila arrastraría `api_tokens` y `user_groups`, pero ningún endpoint borra usuarios.

**Ciclo de vida.** Activa (`revoked_at` NULL) o desactivada, alternando con `PATCH /users/{name}` (`active`). No se puede degradar ni desactivar al último admin activo (409). Los inicios de sesión fallidos se limitan en memoria (`throttle.py`), no aquí.

**Código.** La escriben `api.py` (`create_user`, `update_user`), `account.py` (email propio) y `passwords.py` (`set_user_password`). La lee `get_principal` de todos los servicios.

### `cerebro_auth.groups` {#groups}

Un equipo. Da acceso (`group_scopes`) y define a quién ven los usuarios `owner`.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `slug` | `text` | no | ninguno | Identificador estable que usa la API. |
| `name` | `text` | no | ninguno | Nombre visible. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |

**Restricciones e índices.**

- `UNIQUE (slug)`. Borrar un grupo arrastra `user_groups` y `group_scopes`; los usuarios y el contenido permanecen.

**Ciclo de vida.** Los admins los crean, renombran y borran.

**Código.** `api.py` (`/groups`). La lee cada `get_principal` a través de `user_groups`.

### `cerebro_auth.user_groups` {#user_groups}

Pertenencia, de muchos a muchos.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `user_id` | `uuid` | no | ninguno | El miembro. |
| `group_id` | `uuid` | no | ninguno | El grupo. |

**Restricciones e índices.**

- Clave primaria `(user_id, group_id)`, así que añadir dos veces no hace nada (`ON CONFLICT DO NOTHING`). Las dos claves foráneas con `ON DELETE CASCADE`.

**Ciclo de vida.** Existe mientras el usuario sea miembro.

**Código.** `api.py` (`/groups/{slug}/members`). Se lee para armar la unión de grupos de `owner`, la lista de compañeros y los contextos y categorías compartidos de `user`.

### `cerebro_auth.group_scopes` {#group_scopes}

Lo que abre un grupo. Como máximo una fila por grupo.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `group_id` | `uuid` | no | ninguno | El grupo; también es la clave primaria, de ahí la relación uno a uno. |
| `allowed_modules` | `text[]` | no | ninguno | Subconjunto no vacío de `memory`, `docs`, `flows`, `planner`, `hooks`, `calendar`. |
| `module_scopes` | `jsonb` | no | `'{}'` | Alcance fino por módulo, como `{"memory": {"contexts": ["a"]}, "docs": {"categories": ["b"]}}`. Un módulo sin lista no tiene restricción. |

**Restricciones e índices.**

- `CHECK` de que `allowed_modules` sea un subconjunto no vacío de los cinco módulos. `ON DELETE CASCADE` desde `groups`.

**Ciclo de vida.** Se escribe completa (upsert) cada vez que se define el acceso del grupo.

**Código.** `api.py` (`POST /groups/{slug}/scopes`). La lee cada `get_principal` para `owner` y `user`.

### `cerebro_auth.api_tokens` {#api_tokens}

Todos los tokens bearer salvo el root: tokens de API, sesiones de contraseña y tokens de acceso de conectores. Solo se guarda el hash.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria; el portal la usa para activar o desactivar un token. |
| `token_hash` | `text` | no | ninguno | SHA-256 en hexadecimal del token. |
| `name` | `text` | no | ninguno | Identificador legible, único entre las filas no revocadas. Las sesiones se llaman `session:<usuario>:<8 hex>`. |
| `user_id` | `uuid` | sí | ninguno | La persona en cuyo nombre actúa. NULL = token de servicio (o sesión maestra). |
| `scopes` | `text[]` | no | ninguno | `read`, `write` o ambos. |
| `access_level` | `text` | sí | ninguno | Nivel de un token sin usuario; NULL cuando hay `user_id`, porque rige el nivel del usuario. |
| `allowed_modules` | `text[]` | sí | ninguno | Módulos que el token puede usar (o a los que se limita en `owner`). NULL en un token de usuario = sin restricción propia. |
| `module_scopes` | `jsonb` | no | `'{}'` | Contextos y categorías a los que se limita, con la misma forma que en `group_scopes`. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `revoked_at` | `timestamptz` | sí | ninguno | Con valor = anulado para siempre. |
| `expires_at` | `timestamptz` | sí | ninguno | NULL = no expira (tokens de API y sesiones de línea de comandos). |
| `disabled_at` | `timestamptz` | sí | ninguno | Con valor = apagado, se puede volver a encender. |
| `origin` | `text` | sí | ninguno | `portal`, `cli` o `mcp` en sesiones; NULL = desconocido o token de API. |

**Restricciones e índices.**

- `CHECK (user_id IS NULL) = (access_level IS NOT NULL)`: el nivel sale de un solo sitio. `CHECK user_id IS NOT NULL OR allowed_modules IS NOT NULL`: un token de servicio debe listar módulos. `CHECK` sobre `scopes`, `access_level`, `allowed_modules` y `origin`.
- `UNIQUE (token_hash)` es la búsqueda de cada petición; `api_tokens_token_hash_active_idx` es la misma columna limitada a filas no revocadas. `api_tokens_active_name_idx` es un índice único parcial sobre `name` cuando `revoked_at` es NULL, de modo que un nombre revocado se puede reutilizar. `api_tokens_user_id_idx` sirve para listar y revocar por usuario. `user_id` tiene `ON DELETE CASCADE`.

**Ciclo de vida.** Un token funciona mientras `revoked_at` y `disabled_at` sean NULL, `expires_at` sea NULL o futuro y su usuario (si tiene) no esté desactivado. Activo y apagado se alternan con `PATCH /tokens/{id}`; revocado es definitivo. `mint_session` borra las sesiones que expiraron hace más de 7 días salvo que un refresh token aún las señale.

**Código.** `auth.py` (`create_api_token`, `revoke_api_token`), `passwords.py` (sesiones), `oauth.py` (sesiones de conectores), `account.py` (cerrar sesiones propias). La leen todos los servicios en cada petición.

### `cerebro_auth.oauth_clients` {#oauth_clients}

Conectores que se registraron solos (registro dinámico de clientes). No tienen secreto: son clientes públicos.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `client_id` | `text` | no | ninguno | Identificador aleatorio entregado al registrarse. |
| `client_name` | `text` | sí | ninguno | Nombre que muestra la página de inicio de sesión, recortado a 100 caracteres. |
| `redirect_uris` | `jsonb` | no | ninguno | Array JSON con las direcciones a las que se puede devolver al cliente. |
| `created_at` | `timestamptz` | no | `now()` | Momento del registro. |

**Restricciones e índices.**

- Clave primaria `client_id`. Su borrado arrastra códigos y refresh tokens.

**Ciclo de vida.** Cada registro borra primero los clientes de más de un día que no tienen conexión, y conserva como máximo 1000 sin ella (`MAX_CLIENTS`): el más antiguo cede su lugar. Un cliente con conexión nunca se borra.

**Código.** `oauth.py` (`register`; la lee `authorize`).

### `cerebro_auth.oauth_codes` {#oauth_codes}

Códigos de autorización pendientes de canjear.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `code_hash` | `text` | no | ninguno | SHA-256 del código. |
| `client_id` | `text` | no | ninguno | Cliente al que se emitió. |
| `redirect_uri` | `text` | no | ninguno | Dirección usada; el canje debe enviar la misma. |
| `code_challenge` | `text` | no | ninguno | Challenge PKCE S256. |
| `user_name` | `text` | no | ninguno | Quién inició sesión. |
| `is_master` | `boolean` | no | `false` | Quien entró es el usuario maestro del entorno. |
| `expires_at` | `timestamptz` | no | ninguno | 60 segundos después de emitirse (`CODE_TTL_SECONDS`). |

**Restricciones e índices.**

- Clave primaria `code_hash`; `client_id` con `ON DELETE CASCADE`.

**Ciclo de vida.** Un solo uso: el canje es un `DELETE ... RETURNING`. Las filas expiradas se borran en la siguiente autorización; cambiar la contraseña o cerrar todas las sesiones borra los códigos del usuario.

**Código.** `oauth.py`, `passwords.set_user_password`, `account.py`.

### `cerebro_auth.oauth_refresh_tokens` {#oauth_refresh_tokens}

Una fila viva por conexión de un conector; renueva la sesión de acceso.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `token_hash` | `text` | no | ninguno | SHA-256 del refresh token. |
| `client_id` | `text` | no | ninguno | El conector. |
| `user_name` | `text` | no | ninguno | Cuenta en cuyo nombre actúa. Por nombre, para que quepa el usuario maestro. |
| `is_master` | `boolean` | no | `false` | La cuenta es el usuario maestro. |
| `expires_at` | `timestamptz` | sí | ninguno | Se emite como NULL: solo termina al revocarse. |
| `created_at` | `timestamptz` | no | `now()` | Cuándo se creó la conexión; se conserva al rotar. |
| `session_token_hash` | `text` | sí | ninguno | `token_hash` de la sesión de acceso emitida con él. |
| `connection_id` | `uuid` | no | `gen_random_uuid()` | Id estable de la conexión entre rotaciones; es lo que cierra la página de cuenta. |

**Restricciones e índices.**

- Clave primaria `token_hash`; `client_id` con `ON DELETE CASCADE`. `oauth_refresh_user_idx` sobre `user_name` sirve para cerrar las conexiones de una cuenta.

**Ciclo de vida.** Rota en cada uso: la fila vieja se borra, se anota en `oauth_used_refresh_tokens` y se inserta una nueva, y la sesión de acceso anterior vence al instante. La renovación se rechaza si la sesión enlazada fue revocada o desactivada. Volver a usar un token ya rotado, pasados más de 30 segundos, cierra la conexión.

**Código.** `oauth.py`, `passwords.set_user_password`, `account.py` (cerrar conexiones).

### `cerebro_auth.oauth_used_refresh_tokens` {#oauth_used_refresh_tokens}

Refresh tokens ya canjeados, para notar cuando uno vuelve.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `token_hash` | `text` | no | ninguno | SHA-256 del refresh token anterior. |
| `connection_id` | `uuid` | no | ninguno | La conexión a la que pertenecía. |
| `user_name` | `text` | no | ninguno | Cuenta de la conexión. |
| `is_master` | `boolean` | no | ninguno | La cuenta es el usuario maestro. |
| `used_at` | `timestamptz` | no | `now()` | Cuándo se canjeó. |

**Restricciones e índices.**

- Clave primaria `token_hash`; `oauth_used_refresh_connection_idx` sobre `connection_id`.

**Ciclo de vida.** Se inserta en cada rotación y se borra a los 90 días (`USED_TOKEN_RETENTION_DAYS`).

**Código.** `oauth.py`.

### `cerebro_auth.master_credentials` {#master_credentials}

Una fila como máximo: las credenciales maestras vistas en el último arranque.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `singleton` | `boolean` | no | `true` | Clave primaria; solo admite `true`. |
| `name` | `text` | no | ninguno | `ADMIN_USER`. |
| `password_hash` | `text` | no | ninguno | Hash argon2id de `ADMIN_PASSWORD`. |
| `updated_at` | `timestamptz` | no | `now()` | Cuándo se registraron. |

**Ciclo de vida.** Se comparan en cada arranque: si cambiaron o se quitaron, se cierran las sesiones y conexiones del usuario maestro.

**Código.** `passwords.sync_master_credentials`.

### `cerebro_auth.app_passwords` {#app_passwords}

Las [contraseñas de dispositivo](/docs/concepts/calendar#devices) de CalDAV. No son tokens: ningún inicio de sesión, API ni MCP las acepta.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `user_id` | `uuid` | no | ninguno | Su usuario. |
| `name` | `text` | no | ninguno | Cómo llamó la persona al dispositivo. |
| `password_hash` | `text` | no | ninguno | SHA-256 de la contraseña, que es larga y aleatoria. |
| `include_dates` | `boolean` | no | `true` | Si el dispositivo ve tareas y fechas de proyectos. |
| `created_at` | `timestamptz` | no | `now()` | Creación. |
| `last_used_at` | `timestamptz` | sí | ninguno | Último uso, anotado como mucho una vez por minuto. |
| `revoked_at` | `timestamptz` | sí | ninguno | Revocación. |

**Restricciones e índices.** `UNIQUE (password_hash)`; `app_passwords_user_idx` sobre las no revocadas. `user_id` es `ON DELETE CASCADE`.

**Ciclo de vida.** La revoca su dueño, y todas cuando la contraseña del usuario cambia o se restablece, o se desactiva el usuario.

**Código.** `account.py`; `cerebro-calendar` solo llama a la función `cerebro_auth.app_password_check`.

### `cerebro_auth.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
