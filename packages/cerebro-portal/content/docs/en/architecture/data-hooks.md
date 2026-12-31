# Hooks schema {#data-hooks}

Owned by `cerebro-hooks`. Migrations: `packages/cerebro-hooks/db/migrations/` (`001` and `002`), applied by `cerebro_hooks.db.apply_migrations`.

## Diagram {#diagram}

```mermaid
erDiagram
  hooks ||--o{ runs : "has"
  scripts ||--o{ hooks : "used by"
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

Every schema also has `schema_migrations` (below). The diagram leaves it out.

## Tables {#tables}

### `cerebro_hooks.hooks` {#hooks}

A scheduled webhook or command.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `name` | `text` | no | none | Unique name. |
| `description` | `text` | yes | none | What it is for. |
| `kind` | `text` | no | none | `webhook` or `command`. |
| `enabled` | `boolean` | no | `true` | The schedule is active. |
| `run_at` | `timestamptz` | yes | none | Date of a one-off hook. |
| `cron` | `text` | yes | none | Expression of a repeating hook. |
| `timezone` | `text` | no | `'UTC'` | IANA time zone of the schedule. |
| `next_run_at` | `timestamptz` | yes | none | When it is due; NULL when disabled or done. |
| `timeout_seconds` | `integer` | no | none | Time limit of a run. |
| `method` | `text` | yes | none | Webhook: HTTP method. |
| `url` | `text` | yes | none | Webhook: URL. |
| `headers` | `jsonb` | no | `'[]'` | Webhook: `name`, `value` and `secret` of each header; secret values are encrypted. |
| `body` | `text` | yes | none | Webhook: request body. |
| `retries` | `integer` | no | `0` | Webhook: extra attempts, 0 to 3. |
| `command` | `text` | yes | none | Command: a command line. |
| `script_id` | `uuid` | yes | none | Command: the script to run. |
| `script_args` | `text[]` | no | `'{}'` | Command: arguments of the script. |
| `created_by` | `text` | yes | none | Name recorded as author. |
| `created_by_user_id` | `uuid` | yes | none | Creator (no FK). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last edit. |

**Constraints and indexes.**

- `UNIQUE (name)`. `CHECK` on `kind` and `retries`.
- Exactly one of `run_at` and `cron`. A webhook has `method` and `url`; a command has exactly one of `command` and `script_id`.
- `script_id` refers to `scripts`, so a script in use cannot be deleted. `hooks_due_idx`, on `next_run_at` of the enabled ones.

**Lifecycle.** The scheduler claims a due hook with `FOR UPDATE SKIP LOCKED` and moves `next_run_at` in the same transaction; a one-off hook is disabled then.

**Code.** `api.py` (`create_app`, `definition`), `scheduler.py`, `cron.py`, `secretbox.py`.

### `cerebro_hooks.runs` {#runs}

The history of each hook.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `hook_id` | `uuid` | no | none | The hook. |
| `trigger` | `text` | no | none | `schedule` or `manual`. |
| `scheduled_for` | `timestamptz` | yes | none | Time it was due; NULL for a manual run. |
| `status` | `text` | no | `'running'` | `running`, `success` or `failed`. |
| `started_at` | `timestamptz` | no | `now()` | Start. |
| `heartbeat_at` | `timestamptz` | no | `now()` | Last sign of life of the process running it. |
| `finished_at` | `timestamptz` | yes | none | End. |
| `attempts` | `integer` | no | `0` | Requests or jobs sent. |
| `http_status` | `integer` | yes | none | Webhook: status of the answer. |
| `exit_code` | `integer` | yes | none | Command: exit code. |
| `output` | `text` | yes | none | Answer or output, cut short. |
| `error` | `text` | yes | none | Why it failed. |

**Constraints and indexes.**

- `CHECK` on `trigger` and `status`; `ON DELETE CASCADE` from `hooks`.
- `runs_one_running_idx`, unique on `hook_id` among the running ones: a hook never runs twice at once. `runs_hook_started_idx` for the history.

**Lifecycle.** Created as `running`; a run whose heartbeat stops is marked `failed`. Only the last `HOOKS_KEEP_RUNS` of each hook are kept.

**Code.** `scheduler.py`, `execute.py`.

### `cerebro_hooks.scripts` {#scripts}

The uploaded shell scripts of command hooks.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `name` | `text` | no | none | Unique file name ending in `.sh`. |
| `content` | `text` | no | none | The script. |
| `size_bytes` | `integer` | no | none | Its size. |
| `created_by` | `text` | yes | none | Name recorded as author. |
| `created_by_user_id` | `uuid` | yes | none | Creator (no FK). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last replacement. |

**Constraints and indexes.**

- `UNIQUE (name)`.

**Lifecycle.** Uploaded, replaced and deleted through the API; at most 64 KiB.

**Code.** `api.py`.

### `cerebro_hooks.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
