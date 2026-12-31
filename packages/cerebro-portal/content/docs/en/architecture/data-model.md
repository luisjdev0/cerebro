# Data model

One PostgreSQL 17 instance with pgvector, one database, one schema per service; Redis for the current step of flow runs. This page is the map; each schema has a page with every table and column.

| Schema | Owner | Page |
|---|---|---|
| `cerebro_memory` | `cerebro-memory` | [Memory](/docs/architecture/data-memory) |
| `cerebro_docs` | `cerebro-docs` | [Documents](/docs/architecture/data-documents) |
| `cerebro_flows` | `cerebro-flows` | [Flows](/docs/architecture/data-flows) |
| `cerebro_planner` | `cerebro-planner` | [Planner](/docs/architecture/data-planner) |
| `cerebro_hooks` | `cerebro-hooks` | [Hooks](/docs/architecture/data-hooks) |
| `cerebro_calendar` | `cerebro-calendar` | [Calendar](/docs/architecture/data-calendar) |
| `cerebro_auth` | `cerebro-auth` | [Identity](/docs/architecture/data-access) |

## Across schemas {#across}

No foreign key crosses a schema. Ownership is a `cerebro_auth.users.id` copied into the content rows, and the application checks it. So a schema can be migrated on its own, and nothing in the database stops an owner id from outliving its user (users are deactivated, not deleted).

```mermaid
flowchart LR
  U["cerebro_auth.users.id"]
  subgraph memory["cerebro_memory"]
    m1["memories.owner_user_id"]
    m2["contexts.created_by_user_id"]
    m3["context_preferences.owner_user_id"]
    m4["disambiguation_log.owner_user_id"]
  end
  subgraph docs["cerebro_docs"]
    d1["documents.owner_user_id"]
    d2["categories.created_by_user_id"]
  end
  subgraph flows["cerebro_flows"]
    f1["flow_definitions.owner_user_id"]
    f2["flow_categories.created_by_user_id"]
  end
  subgraph planner["cerebro_planner"]
    p1["tasks.owner_user_id"]
    p2["projects.created_by_user_id"]
  end
  subgraph hooks["cerebro_hooks"]
    h1["hooks.created_by_user_id"]
    h2["scripts.created_by_user_id"]
  end
  subgraph calendar["cerebro_calendar"]
    c1["calendars.created_by_user_id"]
    c2["feeds.user_id"]
  end
  U -.-> m1 & m2 & m3 & m4
  U -.-> d1 & d2
  U -.-> f1 & f2
  U -.-> p1 & p2
  U -.-> h1 & h2
  U -.-> c1 & c2
```

Text references also cross schemas: the `contexts`, `categories` and `projects` lists inside `group_scopes.module_scopes` and `api_tokens.module_scopes` are slugs, so renaming a category leaves those lists pointing at the old slug.

## Conventions {#conventions}

- Primary keys are `uuid` with `gen_random_uuid()`, except `audit_log.id` (a sequence) and natural keys such as token hashes.
- Times are `timestamptz`, set by the database with `now()`.
- States are text with a `CHECK`, not enum types. `memories.status` has no `CHECK`.
- No triggers. The only generated column is `documents.search_vector`.
- `asyncpg` does not decode `jsonb`: the code calls `json.loads` when it reads one.
- Each service sets `search_path` to its schema plus `public` on its pool, so its SQL names tables without a prefix; identity is read as `cerebro_auth.<table>`.

## Migrations {#migrations}

Plain `.sql` files in `packages/<package>/db/migrations/`, run by `apply_migrations` in the service's `db.py` when it starts (the FastAPI lifespan), in file name order, each in one transaction, and recorded in the schema's `schema_migrations`. `cerebro-memory` replaces `{{EMBEDDING_DIM}}` with `EMBEDDING_DIMENSION`. A released file is never edited: a change is a new file. The other services wait in `compose.yaml` for `cerebro-auth` to be healthy, because they read its tables.

A test (`packages/cerebro-cli/tests/test_data_model_docs.py`) applies every migration to a throwaway database and compares each table and column (name, type, null, default) with these pages, in both languages. A schema change without its documentation fails CI.

## Redis {#redis}

Two kinds of key, written by `cerebro_flows.engine`.

| Key | Value | Expiry |
|---|---|---|
| `flow_run:<run_id>` | JSON: `flow_code`, `definition_id`, `definition_version`, `current_step_id`, `status`, `pending_checkpoint` (`{step_id, approved}` or null), `started_at`, `last_activity_at` | `FLOW_RUN_TTL_HOURS` (72) after the last write |
| `flow_lock:<run_id>` | Held while a call changes the run | 30 s, released when the call ends |

The expiry slides on every write (start, next, approve, reject); reading a run does not extend it. The key is deleted when the run completes or aborts. Redis runs with `appendonly yes` and `appendfsync everysec`.

## State that is not stored {#memory-state}

These live in process memory and are lost on restart.

| Where | What | Bound |
|---|---|---|
| `cerebro-auth`, `passwords._failures`, `oauth._registrations` | Failed sign-ins and registrations per account and address | 20,000 keys each |
| `cerebro-mcp`, `_last_disambiguation_ids` | Pending ambiguity of each caller | One per caller |
| `cerebro-mcp`, `http._valid_until` | Tokens already validated | 30 s, 512 entries |
| `cerebro-mcp`, `_ClientProxy` | HTTP clients per token | 64 per module |
