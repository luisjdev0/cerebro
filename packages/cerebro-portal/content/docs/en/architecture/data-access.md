# Identity schema {#data-access}

Owned by `cerebro-auth`. It is the only service that writes here; `cerebro-memory`, `cerebro-docs`, `cerebro-flows`, `cerebro-planner`, `cerebro-hooks` and `cerebro-calendar` read `api_tokens`, `users`, `user_groups` and `group_scopes` on every request with a cross-schema query (they use the `cerebro_auth.` prefix). Migrations: `packages/cerebro-auth/db/migrations/` (`001` to `014`), applied by `cerebro_auth.db.apply_migrations`.

## Diagram {#diagram}

```mermaid
erDiagram
  users |o--o{ api_tokens : "has tokens"
  users ||--o{ user_groups : "belongs to"
  groups ||--o{ user_groups : "has members"
  groups ||--o| group_scopes : "grants"
  oauth_clients ||--o{ oauth_codes : "asked for"
  oauth_clients ||--o{ oauth_refresh_tokens : "keeps"
  users |o..o{ oauth_refresh_tokens : "by user_name, no FK"
  api_tokens |o..o| oauth_refresh_tokens : "by token hash, no FK"
  users ||--o{ app_passwords : "has devices"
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

Every schema also has `schema_migrations` (below). The diagram leaves it and unused tables out. Solid lines are foreign keys; dotted lines are references the application keeps without one.

## Tables {#tables}

### `cerebro_auth.users` {#users}

A person who can own content and sign in. The master user of the environment (`ADMIN_USER`) has no row here.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. The other schemas store it as `owner_user_id` and `created_by_user_id`, without a foreign key. |
| `name` | `text` | no | none | Sign-in name, unique. It is also what OAuth rows refer to. |
| `email` | `text` | yes | none | Contact data only; it does not authenticate. Uniqueness is checked by the application under a lock, not by an index. |
| `access_level` | `text` | no | `'user'` | `user`, `owner` or `admin`. Decides how both permission gates are resolved. |
| `password_hash` | `text` | yes | none | argon2id hash. NULL = the account cannot sign in with a password. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `revoked_at` | `timestamptz` | yes | none | Set = account deactivated: none of its tokens work. Reversible. |
| `failed_attempts` | `integer` | no | `0` | No longer used: sign-in limits are kept in memory. |
| `locked_until` | `timestamptz` | yes | none | No longer used. |

**Constraints and indexes.**

- `CHECK access_level IN ('user','owner','admin')`; `UNIQUE (name)` (its index serves sign-in by name).
- Deleting a row would cascade to `api_tokens` and `user_groups`, but no endpoint deletes users.

**Lifecycle.** Active (`revoked_at` NULL) and deactivated, switched with `PATCH /users/{name}` (`active`). The last active admin cannot be demoted or deactivated (409). Failed sign-ins are limited in memory (`throttle.py`), not here.

**Code.** Written by `api.py` (`create_user`, `update_user`), `account.py` (own email) and `passwords.py` (`set_user_password`). Read by `get_principal` of all the services.

### `cerebro_auth.groups` {#groups}

A team. It gives access (`group_scopes`) and defines who `owner` users can see.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `slug` | `text` | no | none | Stable identifier used in the API. |
| `name` | `text` | no | none | Display name. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |

**Constraints and indexes.**

- `UNIQUE (slug)`. Deleting a group cascades to `user_groups` and `group_scopes`; users and content stay.

**Lifecycle.** Created, renamed and deleted by admins.

**Code.** `api.py` (`/groups`). Read by every `get_principal` through `user_groups`.

### `cerebro_auth.user_groups` {#user_groups}

Membership, many to many.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `user_id` | `uuid` | no | none | The member. |
| `group_id` | `uuid` | no | none | The group. |

**Constraints and indexes.**

- Primary key `(user_id, group_id)`, so adding twice is a no-op (`ON CONFLICT DO NOTHING`). Both foreign keys `ON DELETE CASCADE`.

**Lifecycle.** Exists while the user is a member.

**Code.** `api.py` (`/groups/{slug}/members`). Read to build the group union of `owner`, the list of group mates and the shared contexts and categories of `user`.

### `cerebro_auth.group_scopes` {#group_scopes}

What a group opens. At most one row per group.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `group_id` | `uuid` | no | none | The group; also the primary key, hence one to one. |
| `allowed_modules` | `text[]` | no | none | Non-empty subset of `memory`, `docs`, `flows`, `planner`, `hooks`, `calendar`. |
| `module_scopes` | `jsonb` | no | `'{}'` | Fine scope per module, such as `{"memory": {"contexts": ["a"]}, "docs": {"categories": ["b"]}}`. A module without a list is unrestricted. |

**Constraints and indexes.**

- `CHECK` that `allowed_modules` is a non-empty subset of the five modules. `ON DELETE CASCADE` from `groups`.

**Lifecycle.** Written whole (upsert) every time the group's access is set.

**Code.** `api.py` (`POST /groups/{slug}/scopes`). Read by every `get_principal` for `owner` and `user`.

### `cerebro_auth.api_tokens` {#api_tokens}

Every bearer token except the root one: API tokens, password sessions and the access tokens of connectors. Only the hash is stored.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key; the portal uses it to switch a token on or off. |
| `token_hash` | `text` | no | none | SHA-256 hex of the token. |
| `name` | `text` | no | none | Readable identifier, unique among non-revoked rows. Sessions are named `session:<user>:<8 hex>`. |
| `user_id` | `uuid` | yes | none | The person the token acts as. NULL = service token (or master session). |
| `scopes` | `text[]` | no | none | `read`, `write` or both. |
| `access_level` | `text` | yes | none | Level of a token with no user; NULL when `user_id` is set, because the user's level applies. |
| `allowed_modules` | `text[]` | yes | none | Modules the token may use, or narrows to for `owner`. NULL on a user's token = no restriction of its own. |
| `module_scopes` | `jsonb` | no | `'{}'` | Contexts and categories the token is limited to, same shape as in `group_scopes`. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `revoked_at` | `timestamptz` | yes | none | Set = dead for good. |
| `expires_at` | `timestamptz` | yes | none | NULL = never expires (API tokens and command line sessions). |
| `disabled_at` | `timestamptz` | yes | none | Set = switched off, can be switched on again. |
| `origin` | `text` | yes | none | `portal`, `cli` or `mcp` for sessions; NULL = unknown or API token. |

**Constraints and indexes.**

- `CHECK (user_id IS NULL) = (access_level IS NOT NULL)`: a level comes from exactly one place. `CHECK user_id IS NOT NULL OR allowed_modules IS NOT NULL`: a service token must list modules. `CHECK` on `scopes`, `access_level`, `allowed_modules` and `origin`.
- `UNIQUE (token_hash)` is the lookup of every request; `api_tokens_token_hash_active_idx` is the same column restricted to non-revoked rows. `api_tokens_active_name_idx` is a partial unique index on `name` where `revoked_at` is NULL, so a revoked name can be reused. `api_tokens_user_id_idx` serves per-user listing and revocation. `user_id` is `ON DELETE CASCADE`.

**Lifecycle.** A token works while `revoked_at` and `disabled_at` are NULL, `expires_at` is NULL or future and its user (if any) is not deactivated. Active and disabled alternate with `PATCH /tokens/{id}`; revoked is final. `mint_session` deletes sessions that expired more than 7 days ago unless a refresh token still points to them.

**Code.** `auth.py` (`create_api_token`, `revoke_api_token`), `passwords.py` (sessions), `oauth.py` (connector sessions), `account.py` (closing own sessions). Read on every request by all the services.

### `cerebro_auth.oauth_clients` {#oauth_clients}

Connectors that registered themselves (dynamic client registration). No secret: they are public clients.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `client_id` | `text` | no | none | Random identifier given at registration. |
| `client_name` | `text` | yes | none | Name shown on the sign-in page, cut to 100 characters. |
| `redirect_uris` | `jsonb` | no | none | JSON array of the addresses the client may be sent back to. |
| `created_at` | `timestamptz` | no | `now()` | Registration time. |

**Constraints and indexes.**

- Primary key `client_id`. Its deletion cascades to codes and refresh tokens.

**Lifecycle.** Each registration first deletes clients older than one day that hold no connection, and keeps at most 1000 of those without one (`MAX_CLIENTS`): the oldest gives way. A client with a connection is never removed.

**Code.** `oauth.py` (`register`, read by `authorize`).

### `cerebro_auth.oauth_codes` {#oauth_codes}

Authorization codes waiting to be exchanged.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `code_hash` | `text` | no | none | SHA-256 of the code. |
| `client_id` | `text` | no | none | Client the code was issued to. |
| `redirect_uri` | `text` | no | none | Address used; the exchange must send the same one. |
| `code_challenge` | `text` | no | none | PKCE S256 challenge. |
| `user_name` | `text` | no | none | Who signed in. |
| `is_master` | `boolean` | no | `false` | The signer is the environment's master user. |
| `expires_at` | `timestamptz` | no | none | 60 seconds after issue (`CODE_TTL_SECONDS`). |

**Constraints and indexes.**

- Primary key `code_hash`; `client_id` is `ON DELETE CASCADE`.

**Lifecycle.** Single use: the exchange is a `DELETE ... RETURNING`. Expired rows are removed on the next authorization; changing the password or closing all sessions deletes the user's codes.

**Code.** `oauth.py`, `passwords.set_user_password`, `account.py`.

### `cerebro_auth.oauth_refresh_tokens` {#oauth_refresh_tokens}

One live row per connector connection; it renews the access session.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `token_hash` | `text` | no | none | SHA-256 of the refresh token. |
| `client_id` | `text` | no | none | The connector. |
| `user_name` | `text` | no | none | Account it acts for. By name, so the master user fits. |
| `is_master` | `boolean` | no | `false` | The account is the master user. |
| `expires_at` | `timestamptz` | yes | none | Issued as NULL: it ends only when revoked. |
| `created_at` | `timestamptz` | no | `now()` | When the connection was first made; kept across rotations. |
| `session_token_hash` | `text` | yes | none | `token_hash` of the access session issued with it. |
| `connection_id` | `uuid` | no | `gen_random_uuid()` | Stable id of the connection across rotations; what the account page closes. |

**Constraints and indexes.**

- Primary key `token_hash`; `client_id` is `ON DELETE CASCADE`. `oauth_refresh_user_idx` on `user_name` serves closing an account's connections.

**Lifecycle.** Rotated on every use: the old row is deleted, noted in `oauth_used_refresh_tokens` and a new one inserted, and the previous access session expires at once. A refresh is refused if the linked session was revoked or disabled. Using a rotated token again, more than 30 seconds later, closes the connection.

**Code.** `oauth.py`, `passwords.set_user_password`, `account.py` (closing connections).

### `cerebro_auth.oauth_used_refresh_tokens` {#oauth_used_refresh_tokens}

Refresh tokens already exchanged, to notice when one comes back.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `token_hash` | `text` | no | none | SHA-256 of the old refresh token. |
| `connection_id` | `uuid` | no | none | The connection it belonged to. |
| `user_name` | `text` | no | none | Account of the connection. |
| `is_master` | `boolean` | no | none | The account is the master user. |
| `used_at` | `timestamptz` | no | `now()` | When it was exchanged. |

**Constraints and indexes.**

- Primary key `token_hash`; `oauth_used_refresh_connection_idx` on `connection_id`.

**Lifecycle.** Inserted on each rotation and removed after 90 days (`USED_TOKEN_RETENTION_DAYS`).

**Code.** `oauth.py`.

### `cerebro_auth.master_credentials` {#master_credentials}

One row at most: the master credentials seen at the last start.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `singleton` | `boolean` | no | `true` | Primary key; only `true` is allowed. |
| `name` | `text` | no | none | `ADMIN_USER`. |
| `password_hash` | `text` | no | none | argon2id hash of `ADMIN_PASSWORD`. |
| `updated_at` | `timestamptz` | no | `now()` | When they were recorded. |

**Lifecycle.** Compared at every start: if they changed or were removed, the master's sessions and connections are closed.

**Code.** `passwords.sync_master_credentials`.

### `cerebro_auth.app_passwords` {#app_passwords}

The [device passwords](/docs/concepts/calendar#devices) of CalDAV. They are not tokens: no login, API or MCP accepts them.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `user_id` | `uuid` | no | none | Its user. |
| `name` | `text` | no | none | What the person called the device. |
| `password_hash` | `text` | no | none | SHA-256 of the password, which is long and random. |
| `include_dates` | `boolean` | no | `true` | Whether the device sees tasks and project dates. |
| `created_at` | `timestamptz` | no | `now()` | Creation. |
| `last_used_at` | `timestamptz` | yes | none | Last use, noted at most once a minute. |
| `revoked_at` | `timestamptz` | yes | none | Revocation. |

**Constraints and indexes.** `UNIQUE (password_hash)`; `app_passwords_user_idx` on the ones not revoked. `user_id` is `ON DELETE CASCADE`.

**Lifecycle.** Revoked by its owner, and all of them when the password of the user changes or is reset, or the user is deactivated.

**Code.** `account.py`; `cerebro-calendar` only calls the function `cerebro_auth.app_password_check`.

### `cerebro_auth.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
