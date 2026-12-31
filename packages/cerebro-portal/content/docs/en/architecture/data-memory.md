# Memory schema {#data-memory}

Owned by `cerebro-memory`. Migrations: `packages/cerebro-memory/db/migrations/` (`001` to `013`), applied by `cerebro_memory.db.apply_migrations`. The first four created the tables in `public`; `005_schema_cerebro_memory.sql` moved them here. The connection pool sets `search_path = cerebro_memory, public` (`public` holds the `vector` type).

## Diagram {#diagram}

```mermaid
erDiagram
  contexts ||--o{ memories : "contains"
  contexts ||--o{ context_preferences : "learned terms"
  memories |o--o{ memories : "superseded_by"
  compactions |o--o{ memories : "compaction_id"
  contexts ||--o{ compactions : "compacted"
  memories ||--o{ memory_edges : "from_memory"
  memories ||--o{ memory_edges : "to_memory"
  memories |o..o{ audit_log : "no FK"
  contexts |o..o{ disambiguation_log : "by slug, no FK"
  contexts {
    uuid id PK
    text slug UK
    text name
    text kind
    text description
    timestamptz created_at
    uuid created_by_user_id
    timestamptz archived_at
    timestamptz expires_at
    text project_slug UK
  }
  memories {
    uuid id PK
    uuid context_id FK
    text type
    text title
    text content
    real importance
    real confidence
    text source
    text status
    uuid superseded_by FK
    timestamptz occurred_at
    timestamptz created_at
    timestamptz updated_at
    vector_384 embedding
    uuid owner_user_id
    uuid compaction_id FK
    timestamptz expires_at
  }
  compactions {
    uuid id PK
    uuid context_id FK
    uuid owner_user_id
    text created_by
    timestamptz created_at
    timestamptz undone_at
  }
  memory_edges {
    uuid id PK
    uuid from_memory FK
    uuid to_memory FK
    text relation
    text note
    text created_by
    timestamptz created_at
  }
  context_preferences {
    uuid id PK
    uuid context_id FK
    text term
    real weight
    timestamptz updated_at
    uuid owner_user_id
  }
  disambiguation_log {
    uuid id PK
    text query
    jsonb candidates
    text chosen_context
    text resolved_by
    text agent
    timestamptz created_at
    timestamptz resolved_at
    uuid owner_user_id
  }
  audit_log {
    bigint id PK
    text agent
    text action
    uuid memory_id
    jsonb detail
    timestamptz created_at
  }
```

Every schema also has `schema_migrations` (below). The diagram leaves it and unused tables out. Solid lines are foreign keys; dotted lines are references the application keeps without one.

## Tables {#tables}

### `cerebro_memory.contexts` {#contexts}

A project, person, organization or domain that keeps unrelated memories apart. Shared by everyone who may see it.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `slug` | `text` | no | none | Identifier used by the API and by token and group scopes. |
| `name` | `text` | no | none | Display name; its words count as a mention in the Context Engine. |
| `kind` | `text` | no | none | Free text in the database; the API restricts it to its allowed kinds. |
| `description` | `text` | yes | none | Shown to a model to choose between candidates. |
| `created_at` | `timestamptz` | yes | `now()` | Creation time. |
| `created_by_user_id` | `uuid` | yes | none | Creator (`cerebro_auth.users.id`, no FK). Only they or an admin may change the context; NULL = admin only. |
| `archived_at` | `timestamptz` | yes | none | Set when the context is archived; NULL = not. |
| `expires_at` | `timestamptz` | yes | none | Temporary contexts: from this moment on the context counts as archived, computed when read, with this date as its archive date. NULL = permanent. |
| `project_slug` | `text` | yes | none | Planner project that owns it (no FK); NULL = none. Whoever can use that project has full access inside. |

**Constraints and indexes.**

- `UNIQUE (slug)`. `contexts_project_slug_idx`, unique on `project_slug` when set. `memories.context_id` has no cascade, so a context with memories cannot be deleted by the database alone.

**Lifecycle.** `DELETE /contexts/{slug}` needs admin and answers 409 if it still has memories; with `force=true` it first clears `superseded_by`, deletes the memories and then the context. `POST /contexts/{slug}/archive` and `/unarchive` set and clear `archived_at`: an archived context leaves listings, searches without a named context and automatic scoping, and takes no new or edited memories. A context past its `expires_at` is treated the same way, with no job writing anything; restoring it clears the date.

**Code.** `api.py` (`create_context`, `update_context`, `delete_context`, `list_contexts`); read by `context_engine.py`, `retrieval.py`, `graph.py`.

### `cerebro_memory.memories` {#memories}

One fact, event, procedure or decision, with its embedding.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. A new version of the content has a new id. |
| `context_id` | `uuid` | no | none | The context it belongs to; it never changes on update. |
| `type` | `text` | no | none | `semantic`, `episodic`, `procedural` or `decision` (checked by the API, not by the database). |
| `title` | `text` | no | none | Short title; defaults to the start of the content (80 characters). Part of the full-text index. Writes take up to 500 characters. |
| `content` | `text` | no | none | The memory itself. Rejected if it looks like a credential (`security.find_credential_leak`). Writes take up to 20,000 characters (checked by the API). |
| `importance` | `real` | yes | `0.5` | 0 to 1. Stored and returned; it does not take part in ranking. |
| `confidence` | `real` | yes | `0.8` | 0 to 1. Same as importance: informative. |
| `source` | `text` | yes | none | Who wrote it, set by the server (the authenticated name, or `X-Agent-Name` with the root token). |
| `status` | `text` | yes | `'active'` | `active`, `superseded` or `archived`. There is no `CHECK`; the code is the only writer. |
| `superseded_by` | `uuid` | yes | none | Set on the OLD row: id of the version that replaced it. |
| `occurred_at` | `timestamptz` | yes | none | When the event happened; the timeline uses it, else `created_at`. |
| `created_at` | `timestamptz` | yes | `now()` | Creation time of this row. |
| `updated_at` | `timestamptz` | yes | `now()` | Last change of this row. |
| `embedding` | `vector(384)` | yes | none | Vector of the content only (not the title). Its width follows `EMBEDDING_DIMENSION` at the first migration. |
| `owner_user_id` | `uuid` | yes | none | Owner (`cerebro_auth.users.id`, no FK); NULL if written by the root or a service token, and then only unrestricted callers see it. |
| `client_source` | `text` | yes | none | What the client said about where it came from. Writes take up to 500 characters (checked by the API). |
| `compaction_id` | `uuid` | yes | none | Set on a summary written by a compaction: the compaction that created it. |
| `expires_at` | `timestamptz` | yes | none | Short-term memories: from this moment on the row is left out of search, listings, the timeline and relations unless asked for. NULL = permanent. |

**Constraints and indexes.**

- Foreign keys to `contexts` and to itself (`superseded_by`), both without `ON DELETE`: hard-deleting a version that an older row points to answers 409.
- `memories_embedding_hnsw_idx` (HNSW, cosine) for vector search. `memories_fts_idx` (GIN over `to_tsvector('spanish', title || ' ' || content)`) for full text: the query must use that exact expression. `memories_context_id_idx`, `memories_status_idx` and `memories_owner_user_id_idx` for the filters.

**Lifecycle.** `active` → `superseded` when `PATCH` changes the content (new row inserted in the same transaction, the old one locked `FOR UPDATE`). `active` → `archived` on forget; no endpoint brings it back. `?hard=true` deletes the row. Changing only metadata edits in place. Only `active` rows can be updated (409).

**Code.** `api.py` (`create_memory`, `update_memory`, `delete_memory`); read by `retrieval.hybrid_search`, `graph.get_timeline`, `graph.get_related`, `/stats`, `/size`, `/activity`.

### `cerebro_memory.compactions` {#compactions}

One compaction of a context: a model replaced several memories with a few summaries. It exists so that it can be undone.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `context_id` | `uuid` | no | none | The compacted context. |
| `owner_user_id` | `uuid` | yes | none | Who ran it (`cerebro_auth.users.id`, no FK); NULL for the root or a service token. |
| `created_by` | `text` | no | none | Authenticated name of the caller. |
| `created_at` | `timestamptz` | no | `now()` | When it was applied. |
| `undone_at` | `timestamptz` | yes | none | When it was undone; NULL = in effect. |

**Constraints and indexes.**

- `context_id` cascades. `memories.compaction_id` points here (`ON DELETE SET NULL`). Index on `(context_id, created_at DESC)`.

**Lifecycle.** `POST /contexts/{slug}/compaction` inserts the row, the summaries and marks the replaced memories `superseded` in one transaction. `.../undo` makes them `active` again, archives the summaries and sets `undone_at`.

**Code.** `api.py` (`apply_compaction`, `undo_compaction`, `read_compaction_batch`).

### `cerebro_memory.memory_edges` {#memory_edges}

A typed link between two memories, the lightweight graph.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `from_memory` | `uuid` | no | none | Origin. |
| `to_memory` | `uuid` | no | none | Destination. |
| `relation` | `text` | no | none | `relates_to`, `caused_by`, `part_of`, `contradicts` or `follows`. `supersedes` is not stored: it is derived from `superseded_by`. |
| `note` | `text` | yes | none | Optional explanation. |
| `created_by` | `text` | no | none | Name of the caller that linked them. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |

**Constraints and indexes.**

- `memory_edges_no_self_link`, `memory_edges_relation_check`, and `memory_edges_unique_triple` on `(from_memory, to_memory, relation)`. Both ends `ON DELETE CASCADE`. `memory_edges_from_idx` and `memory_edges_to_idx` serve neighbors in both directions.

**Lifecycle.** Created and deleted; never edited. Archiving a memory keeps its edges.

**Code.** `graph.add_edge`, `graph.delete_edge`, `graph.get_related`.

### `cerebro_memory.context_preferences` {#context_preferences}

What the Context Engine learned: how strongly a word points to a context, per person.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `context_id` | `uuid` | no | none | The context the term points to. |
| `term` | `text` | no | none | A normalized word of a past query. |
| `weight` | `real` | no | `1.0` | Grows by 1.0 each time it is confirmed. |
| `updated_at` | `timestamptz` | no | `now()` | Last confirmation. |
| `owner_user_id` | `uuid` | yes | none | Who taught it; NULL = learned with the root or a service token. |

**Constraints and indexes.**

- `context_preferences_context_id_term_owner_key` is `UNIQUE NULLS NOT DISTINCT (context_id, term, owner_user_id)`, so ownerless rows also upsert. `context_preferences_term_idx` serves the lookup by the words of a query. `ON DELETE CASCADE` from `contexts`.

**Lifecycle.** Weights only grow; nothing decays or prunes them.

**Code.** `context_engine.resolve_disambiguation` (upsert), `context_engine._fetch_preferences` (read, limited by the ownership gate).

### `cerebro_memory.disambiguation_log` {#disambiguation_log}

Every automatic choice of context and every ambiguity returned.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | The `disambiguation_id` returned by a search. |
| `query` | `text` | no | none | The searched text. |
| `candidates` | `jsonb` | no | none | JSON array of `{slug, score}`. |
| `chosen_context` | `text` | yes | none | Slug chosen; NULL while pending. |
| `resolved_by` | `text` | yes | none | `auto`, `agent` or `local_model`; NULL while pending. `user` is counted by `/stats` but no code writes it. |
| `agent` | `text` | yes | none | Caller's name. |
| `created_at` | `timestamptz` | no | `now()` | When the search ran. |
| `resolved_at` | `timestamptz` | yes | none | When the choice was recorded. |
| `owner_user_id` | `uuid` | yes | none | Who searched; only they (or their group, or an admin) can resolve it. |

**Constraints and indexes.**

- No foreign keys. `disambiguation_log_created_at_idx`, `disambiguation_log_resolved_by_idx` and `disambiguation_log_owner_user_id_idx` serve the statistics and the export.

**Lifecycle.** Pending → resolved once (a second resolution answers 409). Never pruned. A search with no signal at all writes nothing.

**Code.** `context_engine._log_disambiguation` and `resolve_disambiguation`; `/stats`, `/disambiguations/export`.

### `cerebro_memory.audit_log` {#audit_log}

Which caller did what with memories.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `bigint` | no | sequence | Sequential key; its order is the order of the log. |
| `agent` | `text` | no | none | Caller's name. |
| `action` | `text` | no | none | `remember`, `search`, `update`, `forget`, `add_edge`, `delete_edge`, `resolve_disambiguation` or `delete_context`. |
| `memory_id` | `uuid` | yes | none | Memory affected, if one. No FK: the entry survives its deletion. |
| `detail` | `jsonb` | yes | none | JSON with the parameters; searches store the query text. |
| `created_at` | `timestamptz` | yes | `now()` | When. |

**Constraints and indexes.**

- Only the primary key.

**Lifecycle.** Append only, never pruned. It is written after the change, outside its transaction.

**Code.** `api.log_audit`; read by `GET /logs` (admin).

### `cerebro_memory.api_tokens` {#api_tokens}

Legacy table of the first versions. Nothing reads or writes it: tokens live in `cerebro_auth.api_tokens`.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `token_hash` | `text` | no | none | Hash of the old token. |
| `name` | `text` | no | none | Its name. |
| `scopes` | `text[]` | no | none | `read`, `write`, `admin`. |
| `allowed_contexts` | `text[]` | yes | none | Old context limit. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `revoked_at` | `timestamptz` | yes | none | Revocation time. |

**Constraints and indexes.**

- `CHECK` on `scopes`; `UNIQUE (token_hash)`; `api_tokens_active_name_idx` and `api_tokens_token_hash_active_idx` as they were.

**Lifecycle.** Frozen. Kept because released migrations are never edited.

**Code.** None.

### `cerebro_memory.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
