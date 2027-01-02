# Flows schema {#data-flows}

Owned by `cerebro-flows`. Migrations: `packages/cerebro-flows/db/migrations/` (`001` to `008`), applied by `cerebro_flows.db.apply_migrations`. The current step of a run is not here but in [Redis](/docs/architecture/data-model#redis).

## Diagram {#diagram}

```mermaid
erDiagram
  flow_categories ||--o{ flow_definitions : "contains"
  flow_definitions ||--o{ flow_definition_versions : "versions"
  flow_definitions ||--o{ flow_runs : "executions"
  flow_runs ||--o{ flow_run_events : "history"
  flow_definition_versions |o..o{ flow_runs : "definition_version, no FK"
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

Every schema also has `schema_migrations` (below). The diagram leaves it and unused tables out. Solid lines are foreign keys; dotted lines are references the application keeps without one.

## Tables {#tables}

### `cerebro_flows.flow_categories` {#flow_categories}

Groups flows and gives their codes a prefix.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `slug` | `text` | no | none | What token and group scopes name. |
| `code` | `text` | no | none | Prefix of the codes, stored in upper case. |
| `name` | `text` | no | none | Display name. |
| `description` | `text` | yes | none | What goes in it. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change. |
| `created_by_user_id` | `uuid` | yes | none | Creator (no FK). Only they or an admin change it. |
| `archived_at` | `timestamptz` | yes | none | Set when the category is archived; NULL = not. |

**Constraints and indexes.**

- `UNIQUE (slug)` and `UNIQUE (code)`.

**Lifecycle.** Deleting is for admins and cascades to definitions, versions, runs and events. Archiving sets `archived_at`: the category and its flows leave listings and no flow in it is created, edited or started. A single flow is archived with `flow_definitions.status`.

**Code.** `api.py` (`/categories`).

### `cerebro_flows.flow_definitions` {#flow_definitions}

A flow. Its content is in the versions table.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `category_id` | `uuid` | no | none | Category. |
| `code` | `text` | no | none | Public identifier, such as `OPS-1`: category code and next number. |
| `name` | `text` | no | none | From `metadata.name` of the YAML. |
| `description` | `text` | yes | none | From `metadata.description`. |
| `status` | `text` | no | `'active'` | `active` or `archived`, set by the archive endpoints. An archived flow is left out of listings and cannot start new runs or take new versions. |
| `current_version` | `integer` | no | `1` | Version new runs will use. |
| `created_by` | `text` | yes | none | Name recorded as author. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last new version. |
| `owner_user_id` | `uuid` | yes | none | Owner (no FK); governs the flow and its runs. |

**Constraints and indexes.**

- `UNIQUE (code)`; `flow_definitions_status_check`; `category_id` `ON DELETE CASCADE`; `flow_definitions_category_id_idx`.

**Lifecycle.** Created at version 1 with the category row locked `FOR UPDATE`, so two creations do not get the same code. Each update adds a version and moves `current_version`.

**Code.** `api.py` (`create_flow`, `update_flow`, `delete_flow`); `engine.start_run`.

### `cerebro_flows.flow_definition_versions` {#flow_definition_versions}

The YAML of every version, never modified.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `definition_id` | `uuid` | no | none | The flow. |
| `version_number` | `integer` | no | none | 1, 2, 3… |
| `yaml_content` | `text` | no | none | The definition as written. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |

**Constraints and indexes.**

- `UNIQUE (definition_id, version_number)`; `ON DELETE CASCADE`; `flow_definition_versions_definition_id_idx`.

**Lifecycle.** Append only.

**Code.** `create_flow`, `update_flow`; `engine._load_definition` reads and parses it on every step.

### `cerebro_flows.flow_runs` {#flow_runs}

One execution: which version and how it ended.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `run_id` | `uuid` | no | `gen_random_uuid()` | Primary key, also in the Redis key. |
| `definition_id` | `uuid` | no | none | The flow. |
| `definition_version` | `integer` | no | none | Version fixed at start; editing the flow does not affect the run. |
| `status` | `text` | no | `'in_progress'` | `in_progress`, `completed` or `aborted`. |
| `started_at` | `timestamptz` | no | `now()` | Start. |
| `completed_at` | `timestamptz` | yes | none | End, completed or aborted. |

**Constraints and indexes.**

- `flow_runs_status_check`; `definition_id` `ON DELETE CASCADE`.

**Lifecycle.** `in_progress` → `completed` when the run enters a terminal step; → `aborted` with abort. Both are final. A run whose Redis key expired stays `in_progress` for ever; listings report it as expired.

**Code.** `engine.py`; `api.py` (`browse_runs`, `get_run`).

### `cerebro_flows.flow_run_events` {#flow_run_events}

The audit trail of a run.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `run_id` | `uuid` | no | none | The run. |
| `event_type` | `text` | no | none | `step_entered`, `decision_taken`, `checkpoint_approved`, `checkpoint_rejected`, `completed` or `aborted`. |
| `step_id` | `text` | yes | none | Step concerned. |
| `payload` | `jsonb` | yes | none | JSON: the decision taken, or the rejection or abort reason. |
| `created_at` | `timestamptz` | no | `now()` | When. |
| `seq` | `bigint` | no | sequence | Global insertion order; `/logs` pages with it. |

**Constraints and indexes.**

- `run_id` `ON DELETE CASCADE`; `flow_run_events_run_id_idx` on `(run_id, created_at)` for one run; `flow_run_events_seq_idx` on `seq DESC` for the global log.

**Lifecycle.** Append only.

**Code.** `engine._log_event`; `api.py` (`run_events`, `get_logs`).

### `cerebro_flows.transfer_links` {#transfer_links}

Temporary links to export or import a category without the token of whoever asks for them.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `token_hash` | `text` | no | none | Hash of the link's secret; the secret is not stored. Primary key. |
| `caller_hash` | `text` | no | none | Hash of the token that asked for the link; resolved again when it is used. |
| `action` | `text` | no | none | `export` or `import`. |
| `params` | `jsonb` | no | none | Options fixed when the link was made. |
| `expires_at` | `timestamptz` | no | none | When it stops working (10 minutes later). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |

**Constraints and indexes.**

- `PRIMARY KEY (token_hash)`; `CHECK` on `action`.

**Lifecycle.** The row is deleted when the link is used (it works once). Expired ones are deleted when another is made.

**Code.** `links.py`.

### `cerebro_flows.api_tokens` {#api_tokens}

Legacy table from before unified authentication. Nothing reads or writes it.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `token_hash` | `text` | no | none | Hash of the old token. |
| `name` | `text` | no | none | Its name. |
| `scopes` | `text[]` | no | none | `read`, `write`, `admin`. |
| `allowed_categories` | `text[]` | yes | none | Old category limit. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `revoked_at` | `timestamptz` | yes | none | Revocation time. |

**Constraints and indexes.**

- `CHECK` on `scopes`; `UNIQUE (token_hash)`; `api_tokens_active_name_idx`, `api_tokens_token_hash_active_idx`.

**Lifecycle.** Frozen.

**Code.** None.

### `cerebro_flows.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
