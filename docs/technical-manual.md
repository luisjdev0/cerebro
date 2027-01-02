# cerebro — Technical Manual

This is a reference manual for developers who want to understand cerebro's
architecture deeply enough to contribute, extend, or self-host it. It documents
internals: data models, API surfaces, protocols, and the design decisions behind
them, verified against the source in this repository as of the state of `main`.

It intentionally does **not** cover day-to-day usage (that's a separate User
Manual) or "how an AI agent should behave in this repo" (that's `CLAUDE.md`,
which this manual assumes you've read for the contribution workflow: branching
rules, the test-server policy, merge approval, etc. — those facts are not
repeated here).

This manual supersedes the original monorepo-migration decision log
(`ecosistema-cerebro.md`, written in Spanish and superseded in places by later
work such as `cerebro-flows` and the gateway) as the canonical architecture
reference. That original document is archived outside this repo, not deleted
— ask if you need to consult it for historical context.

---

## 1. Architecture overview

### 1.1 What cerebro is

cerebro is a self-hosted ecosystem that gives an AI model (or several,
model-agnostically) three complementary long-term capabilities:

- **Persistent memory** — short, atomic, distilled facts/events/decisions with
  hybrid retrieval and automatic scoping (`cerebro-memory`).
- **Complete documents** — full Markdown documents that are deliberately *not*
  distilled, with categories, versioning, and archiving (`cerebro-docs`).
- **Step-by-step workflow execution** — a "traffic light" engine that reveals a
  YAML-defined procedure to a model one step at a time, with decisions and
  human-approval checkpoints (`cerebro-flows`).

All three are consumed the same way: via a single MCP server (`cerebro-mcp`) or
a single CLI (`cerebro-cli`), both built on a shared, business-logic-free HTTP
SDK (`cerebro-clients`).

### 1.2 Monorepo rationale

The repo is a single monorepo (`packages/`) rather than one repo per service.
The reasoning: the actual shared
resource is *deployment* — one `compose.yaml`, one Postgres instance — and a
polyrepo would need an "umbrella" repo with `include:` plus sibling checkouts
on disk just to reconstruct that, complexity that exists only to preserve repo
separation, not to solve a real problem. A monorepo keeps `compose.yaml` at the
root with no tricks, while every package still builds and deploys
independently (each service package has its own `Dockerfile`). The usual
monorepo cost — mixed versioning across modules moving at different speeds —
doesn't apply here: there are no third parties consuming these packages and no
CI depending on separate tags. If a module ever needs to be split out, that's a
mechanical `git filter-repo`/`git subtree split` operation, paid only if it's
ever actually needed ("earn your complexity").

### 1.3 The four-layer pattern

Every feature, in every service module, is implemented through the same four
layers, always in this order:

1. **SQL migration** (`packages/<package>/db/migrations/*.sql`) — plain
   numbered `.sql` files, applied in filename order by a tiny runner in
   `db.py`, tracked in a `schema_migrations` table. Each service owns one
   Postgres **schema** (`cerebro_memory`, `cerebro_docs`, `cerebro_flows`), all
   in the **same shared Postgres instance** (`pgvector/pgvector:pg17`).
2. **FastAPI API** (`packages/<package>/src/<package>/api.py`) — token auth
   (`Authorization: Bearer`), `read`/`write`/`admin` scopes, plus fine-grained
   per-token restriction (`allowed_contexts` in memory, `allowed_categories` in
   docs/flows). All business logic lives here (or in modules it imports, e.g.
   `retrieval.py`, `context_engine.py`, `sections.py`, `engine.py`) — nothing
   below this layer has its own logic.
3. **Client in `cerebro-clients`** (`memory_client.py` / `docs_client.py` /
   `flows_client.py`) — one method per HTTP endpoint, a 1:1 mapping, zero
   validation or business logic of its own — only payload translation and
   error normalization (`CerebroAPIError` / `CerebroConnectionError`).
4. **MCP tools** (`cerebro-mcp/src/cerebro_mcp/server.py`) and **CLI
   subcommands** (`cerebro-cli/src/cerebro_cli/*_commands.py`) — thin
   adapters: each tool/command calls a client method and translates the
   result or exception into either a normal return value or, for MCP tools,
   `{"error": "<message>"}` — an MCP tool must never let a raw exception
   propagate to the calling model.

A documented real bug from following this pattern: `from __future__ import
annotations` must **not** be added to any `api.py` that defines nested
dependencies (`Depends(get_pool)` declared *inside* `create_app()`) — it breaks
FastAPI's dependency resolution at runtime, because FastAPI inspects live
function objects/annotations to build the dependency graph, and the
`__future__` import turns every annotation into a lazily-evaluated string.
`cerebro-flows` hit this for real; the fix commit is in its history.

### 1.4 Shared Postgres, one schema per service, Redis only for flows

One Postgres instance (`pgvector/pgvector:pg17`, container `cerebro-postgres`)
hosts one logical schema per service:

| Schema | Owner service | Extensions it relies on |
|---|---|---|
| `cerebro_memory` | `cerebro-memory` | `vector` (pgvector, HNSW index), `pgcrypto` |
| `cerebro_docs` | `cerebro-docs` | `pgcrypto` |
| `cerebro_flows` | `cerebro-flows` | `pgcrypto` |
| `cerebro_planner` | `cerebro-planner` | `pgcrypto` |
| `cerebro_hooks` | `cerebro-hooks` | `pgcrypto` |

`vector`/`pgcrypto` are installed in `public` (shared extensions, not owned by
any one service) and each service's connection pool sets
`search_path = "<its schema>, public"` so unqualified SQL in its migrations
lands in the right schema while extension types/functions still resolve via
the `public` fallback. On a *fresh* database, a service's early migrations run
before its own `CREATE SCHEMA` exists yet (or, for `cerebro-memory`, before
`005_schema_cerebro_memory.sql` runs), so Postgres falls back to creating
things in `public` — that migration then moves everything into the schema in
the same startup run, making it idempotent whether the database is fresh or
pre-existing.

Cross-schema access between services is a hard rule: **never**. If a memory
needs to reference a full document, it does so via a URI in its content
(`cerebro-docs://category/slug`), never an FK/join — the same convention
`security.py` already uses for secret references (`secret://env/name`).

There are two narrow exceptions. Every content service reads the shared `cerebro_auth`
schema (§4). And **project spaces** (§3.3.1): cerebro-memory and cerebro-docs each publish
SQL functions in their own schema (`project_space_create`, `_archive`, `_count`,
`_delete`, and `context_access` / `category_access`) that cerebro-planner calls inside its
own transaction, so that a project and what it owns are created, archived and deleted
together or not at all. The planner never reads or writes their tables itself, and they
never read `cerebro_planner`: the only link is `project_slug` on their own rows. Planner
answers `503` while those functions are missing (the other two services not yet upgraded);
in `compose.yaml` it starts after both are healthy.

**Redis is used by `cerebro-flows` only.** It stores exclusively the mutable
*pointer* of an in-progress run (`flow_run:<run_id>` → current step id, pending
checkpoint state), never the flow's full definition — see §5.4. `compose.yaml`
documents that Redis isn't exclusive to flows architecturally (any future
module needing fast ephemeral state could use the same instance/database
index), it's just flows' first consumer.

### 1.5 Deployment topology

Three ways to run the stack, all supported by the same `compose.yaml`:

- **Local dev**: only Postgres (+Redis) in Docker (`docker compose up -d`, no
  profile), each API run directly with Python
  (`python -m cerebro_memory.main`, etc.) for instant reload.
- **Full Docker** (`docker compose --profile full up -d`): Postgres, Redis, and
  all the APIs as containers, each built from its own multi-stage
  `Dockerfile`. `cerebro-memory`'s image pre-downloads the embeddings model at
  *build* time so the container starts in seconds, not minutes.
  `docker compose up -d` without `--profile full` still only starts
  Postgres+Redis — day-to-day local dev is unaffected by the profile's
  existence.
- **Gateway-fronted**: the `full` profile also brings up `cerebro-gateway`
  (Caddy), which exposes the APIs behind one port via path-prefix
  routing — see §6.

Each internal API listens on port 8000 *inside* its container; `compose.yaml`
maps each to a different host port via `.env`
(`CEREBRO_MEMORY_HOST_PORT`/`CEREBRO_DOCS_HOST_PORT`/`CEREBRO_FLOWS_HOST_PORT`/
`CEREBRO_PLANNER_HOST_PORT`/`CEREBRO_HOOKS_HOST_PORT`, defaults 8005/8006/8007/8009/8011) — nothing is ever hardcoded, everything is
`${VAR:-default}`.

```
Agent (Claude / GPT / Gemini / custom)
        |
        v
   cerebro-mcp (stdio)  or  cerebro-cli
        |                                  thin adapters, no business logic
        v                                  of their own (except import-markdown,
  cerebro-clients (shared httpx SDK)        backup/restore)
        |
        +----------------+----------------+----------------+
        v                v                v
  cerebro-memory API   cerebro-docs API   cerebro-flows API      (FastAPI)
        |                |                |
        v                v                v
  cerebro_memory       cerebro_docs      cerebro_flows      (Postgres schemas,
  schema                schema            schema + Redis     same instance)
```

---

## 2. Per-package deep dive

### 2.1 `cerebro-memory`

**Responsibility**: semantic/episodic/procedural/decision memory with hybrid
(vector + full-text) retrieval, a no-LLM "Context Engine" for automatic scope
resolution, a lightweight relationship graph, and a timeline view. This is the
oldest package (it began life as the standalone project `knowledgeos`; several
identifiers — the `kos_` token prefix, the default Postgres user/db name
`knowledgeos`, the Docker volume `knowledgeos-pgdata` — still carry that name
on purpose, because renaming them would orphan real production data rather
than migrate it).

**Data model** (`db/migrations/001_init.sql` → `007_creators_and_learning_owners.sql`):

| Table | Purpose | Notable columns |
|---|---|---|
| `contexts` | The unit of isolation — a project, client, or life domain. First-class, not a free-text tag. | `slug` (unique), `name`, `kind` (`project`\|`domain`\|`person`\|`org`), `description` (used by the LLM to disambiguate), `created_by_user_id` (who may edit it, §4.2) |
| `memories` | The atomic unit of memory. | `context_id` FK, `type` (`semantic`\|`episodic`\|`procedural`\|`decision`), `importance`/`confidence` (0..1), `status` (`active`\|`superseded`\|`archived`), `superseded_by` (self-FK), `occurred_at`, `embedding vector({{EMBEDDING_DIM}})` |
| `audit_log` | Append-only record of who did what. | `agent`, `action` (`search`\|`remember`\|`update`\|`forget`\|…), `memory_id`, `detail JSONB` |
| `disambiguation_log` | Every Context Engine scoping decision, resolved or pending. | `query`, `candidates JSONB`, `chosen_context`, `resolved_by` (`auto`\|`agent`\|`user`\|`local_model`, NULL until resolved), `owner_user_id` |
| `context_preferences` | Learned `(context, term) → weight` boosts, fed by resolved disambiguations. | `context_id` FK, `term`, `weight`, `owner_user_id`, unique `(context_id, term, owner_user_id)` with `NULLS NOT DISTINCT` |
| `memory_edges` | Explicit directed relationships between memories — a lightweight graph **in Postgres**, not a dedicated graph database. | `from_memory`/`to_memory` FKs (`ON DELETE CASCADE`), `relation` (CHECK-constrained vocabulary), unique `(from, to, relation)` triple, `CHECK (from_memory <> to_memory)` |
| `api_tokens` | Named, scoped bearer tokens (see §4). | `token_hash` (SHA-256, never plaintext), `scopes TEXT[]`, `allowed_contexts TEXT[]` (NULL = all) |

`{{EMBEDDING_DIM}}` in `001_init.sql` is a template placeholder substituted by
`db.py` with `settings.embedding_dimension` before execution, so the pgvector
column width always matches the configured embedding model.

`memories_embedding_hnsw_idx` (HNSW/cosine) and `memories_fts_idx` (GIN,
`to_tsvector('spanish', title || ' ' || content)`) are the two indexes hybrid
retrieval fuses over.

**Notable design decisions**:

- **Hybrid retrieval via Reciprocal Rank Fusion** (`retrieval.py`): a vector
  (HNSW cosine) ranking and a full-text (Spanish `tsvector`) ranking are each
  computed independently (top `candidate_pool=50` each), then combined with
  standard RRF (`score(id) = Σ 1/(k+rank)`, `k=60`, Cormack et al.) rather than
  a hand-tuned weighted blend. `reciprocal_rank_fusion`/`fuse_rankings` are
  pure functions with no I/O, kept separate specifically so they're
  unit-testable without a database.
- **The Context Engine does not call an LLM** (`context_engine.py`). The
  "auxiliary model" for scope decisions is deliberately the model already in
  the conversation — Phase 2's whole premise is that automatic scoping should
  be cheap and deterministic: an unfiltered preliminary retrieval (top ~20),
  scored per context as `RRF-sum + context_preferences boost + explicit-mention
  boost`, decided by two independently-tunable thresholds (dominance *and*
  margin over the runner-up, so a 51/49 split is never declared "dominant").
  If nothing dominates, 2–4 candidate contexts are returned *with* a few real
  results each as evidence, rather than silently merging memories from
  different contexts. See §"API reference" and `config.py` for the exact
  threshold variables and their calibrated defaults.
- **An optional local classifier is wired in but off by default**
  (`AmbiguityResolver` / `NullResolver` / `OllamaResolver`, Phase 4). It is
  invoked *only* after the deterministic Phase 2 scoring has already decided a
  case is ambiguous — it never replaces that scoring, only tries to resolve
  what it already gave up on. Any failure (Ollama unreachable, timeout,
  unparseable response, a slug outside the candidate set) falls silently back
  to the ambiguous-to-agent behavior; the docstring is explicit that "this must
  NEVER be able to break a search." Gated on purpose behind `CONTEXT_ENGINE_RESOLVER=ollama`
  because there is, by design, no training data to justify it yet (~500 real
  disambiguations is the documented threshold before it's worth revisiting;
  `GET /disambiguations/export` / `cerebro memory export-disambiguations`
  exists to produce that dataset when the time comes).
- **Content updates never edit in place.** `PATCH /memories/{id}` with a new
  `content` inserts a *new* row (carrying over any `title`/`type`/`importance`/
  `confidence`/`occurred_at` sent with it) and marks the old one
  `status='superseded', superseded_by=<new id>` inside a
  transaction with `SELECT ... FOR UPDATE` — the full history survives, and
  retrieval simply excludes `superseded` rows unless `include_superseded=true`
  is passed.
  A PATCH that changes only metadata (`title`, `type`, `importance`, `confidence`,
  `occurred_at`) updates the row in place and keeps its id: it is the same
  knowledge, so it creates no version. `PATCH /contexts/{slug}` edits a context's
  `name`/`kind`/`description`; the slug is immutable because token and group
  scopes reference it. Only its creator or an admin may (§4.2).
- **The relationship graph lives in the same Postgres, not a dedicated graph
  database** (`graph.py`, `memory_edges` table) — an explicit project rule.
  The relation vocabulary is a Postgres `CHECK`, not free text:
  `relates_to`, `caused_by`, `part_of`, `contradicts`, `follows`. A second,
  *virtual* relation, `supersedes`, is derived on read from
  `memories.superseded_by` and is never materialized as a row in
  `memory_edges` — `get_related()` synthesizes it. `GET
  /memories/search?expand=true` reuses the same neighbor lookup to attach a
  separate `related` block (never merged into `results`, so it can't perturb
  retrieval metrics) for the top 3 hits, with a cross-context rule: a neighbor
  from a *different* context than the one the search resolved to is only
  included if reached via an *explicit* edge (an intentional bridge), never via
  the virtual supersedence chain.
- **Credential-leak rejection** (`security.py`): `POST /memories` and `PATCH
  /memories/{id}` run the content (and title) through a small set of regexes
  (AWS access keys, GitHub tokens, `sk-...`-style API keys, Slack tokens,
  inline `password=`/`secret=` assignments, connection strings with embedded
  credentials) and reject (422) anything that matches, pointing the caller at
  the sanctioned `secret://<env>/<name>` reference convention instead. This is
  `cerebro-memory`-only; `cerebro-docs` deliberately does *not* filter content
  (§2.2). Content is capped at 20,000 characters and titles at 500 on create and
  update; reads return stored rows whatever their size.
- **Embedding provider is an abstraction, not a hardcoded model call**
  (`embeddings.py`): `EmbeddingProvider` is an ABC with separate
  `embed_query`/`embed_passage` methods (kept distinct because some model
  families, e.g. E5, need different prefixes for queries vs. stored passages —
  the current default model doesn't, so both delegate to the same call today).
  `build_embedding_provider()` tries `FastEmbedProvider` (local, CPU-only, ONNX
  via `fastembed`, no API keys) first and falls back to
  `SentenceTransformersProvider` only if `fastembed` fails to import.
- **The Markdown importer distills, on purpose** (`markdown_importer.py`):
  cerebro-memory's whole model is "memory over conversation" — short, distilled
  facts, not source dumps. Its importer recognizes three formats in preference
  order (Claude Code frontmatter → `MEMORY.md` index → generic heading-split
  Markdown) and unconditionally truncates any fenced code block longer than 30
  lines to `[code truncated]` before anything else — a full source dump is
  exactly what this package is *not* meant to store (that's `cerebro-docs`'
  job). This module is pure parsing (filesystem only, no API/DB calls) so it's
  testable with fixtures alone; orchestration (dedup search, `POST /memories`
  calls, 422 handling, the final report) lives in `cerebro-cli`.

### 2.2 `cerebro-docs`

**Responsibility**: a repository of complete Markdown documents — the opposite
end of the spectrum from memory. Explicitly **not** formal memory: no
retrieval semantics, no distillation, no truncation. Categories, full version
history, partial patches by section, archiving, hidden/locked categories, and
slug redirects.

**Data model** (`db/migrations/001_init.sql`, `002_archive_hidden_redirects.sql`,
`004_search.sql`):

| Table | Purpose | Notable columns |
|---|---|---|
| `categories` | Formal, explicit-creation grouping — like `contexts` in memory, not a copied string. | `slug` (unique), `name`, `description`, `hidden BOOLEAN`, `locked BOOLEAN` (CHECK: `locked` requires `hidden`) |
| `documents` | Full Markdown, never truncated. | `category_id` FK, `slug`, `title`, `content`, `status` (`active`\|`archived`), `search_vector TSVECTOR` (generated/STORED column, always in sync, no trigger needed), unique `(category_id, slug)` |
| `document_versions` | Full snapshot taken *before* every write. | `document_id` FK (`ON DELETE CASCADE`), `content`, `title`, `category_id`, `version_number`, unique `(document_id, version_number)` |
| `slug_redirects` | "Symlink"-style record of an old `(category, slug)` coordinate pointing at the current `document_id`. Never chained. | `old_category`, `old_slug`, `document_id` FK (`ON DELETE CASCADE`), unique `(old_category, old_slug)` |
| `api_tokens` | Same shape as memory's, with `allowed_categories` instead of `allowed_contexts`. | see §4 |

**Notable design decisions**:

- **Search is Postgres full-text, tuned by measurement** (`packages/cerebro-docs/evals/`).
  `search_vector` uses the `cerebro_docs.search` configuration (`unaccent`, then `spanish_stem`;
  numbers, URLs and file names as in `simple`). `add_search_filter` (`api.py`) requires every
  word and, only when nothing visible to the caller has them all, takes documents with at least
  half of the meaningful words; queries with quotes, `-word` or `or` are never relaxed. The
  decision is made over the filtered rows before paging, so category and ownership gates apply to
  both steps. Title weighting, prefix matching and `pg_trgm` were measured and not adopted.
- **`category_id` is a foreign key, never a copied string** — for the same
  reason `contexts` is a table in memory: renaming a category is *one* row
  updated (`PATCH /categories/{slug}`), and every document's logical route
  (`/{category}/{slug}`) changes for free when the join resolves, without
  touching `documents` at all.
- **Slug collisions fail loudly, never auto-suffix or silently overwrite.**
  `UNIQUE (category_id, slug)` at the DB level; at the API level, a collision
  on `POST /documents` returns 409 pointing at the existing document and
  suggesting `PATCH /documents/{id}` — the same conservative "never guess"
  criterion applied throughout the codebase (see `Edit`-tool-style ambiguity
  handling below).
- **Mandatory write transactionality**: every content-changing endpoint
  (`PATCH /documents/{id}`, `PATCH /documents/{id}/section`) does `SELECT ...
  FOR UPDATE OF d`, then inserts the *pre-write* snapshot into
  `document_versions`, then applies the `UPDATE` — all inside one transaction.
  Without the row lock taken *before* the read, two near-simultaneous requests
  could both read the same "previous" content and produce a duplicated
  snapshot instead of a true version chain; Postgres's own serialization of
  concurrent `UPDATE`s on the same row is what makes "no extra locking beyond
  this" sufficient (no optimistic-locking mechanism was added on top).
- **Partial patch by heading** (`sections.py`, `PATCH
  /documents/{id}/section`): a *section* is defined as "from a heading to the
  next heading of the same level or higher" — deliberately re-implemented here
  (not shared as a package) from the same idea as
  `cerebro_memory.markdown_importer.HEADING_RE`, generalized to heading levels
  1–6 instead of 1–2 because full documents can be arbitrarily deep, unlike
  distilled top-level memories. Operations: `replace`, `append`,
  `insert_after`, `insert_before`, `delete`. A duplicate (ambiguous) heading
  **always** fails, even with `create_if_missing=true` — it is never guessed,
  the same criterion Claude Code's own `Edit` tool applies to `old_string`
  uniqueness. `create_if_missing=true` appends a new section at the given
  `new_heading_level` (default 2) when the heading doesn't exist yet. Lines
  inside fenced code blocks (backticks or tildes; an unclosed fence runs to the
  end) are never headings.
- **Reading by parts** uses the same parser: `GET
  /documents/{category}/{slug}?view=outline` (headings and section sizes, no
  `content`) and `?section=` (one section), applied after the redirect and
  ownership checks.
- **Hidden and locked categories**: `hidden=true` removes a category from `GET
  /categories`/unfiltered `GET /documents` listings, but it's still directly
  reachable by anyone who knows its exact slug (creating/reading a document in
  it isn't filtered, only the *listing* is) — toggleable via `PATCH
  /categories/{slug}`. `GET /categories?include_hidden=true` lists them too (the
  category scope still applies); only the portal's Categories screen and its
  document list ask for it. `locked=true` can only be set at creation time (there is
  no endpoint to unset it, ever) and requires `hidden=true` — meant for
  reference content that must never become navigable (e.g. the support `.md`
  files a `cerebro-flows` step might reference internally).
- **Archiving is a status flag, not title-prefix hackery.** An earlier
  approach literally prefixed titles with `[ARCHIVADO]`; migration 002
  replaces that with a real `status` column plus a dedicated listing endpoint
  (`GET /documents/archived`), never mixed into the normal listing.
- **Slug redirects, never chained.** Renaming a document or moving/renaming its
  category writes a redirect row pointing the *old* `(category, slug)`
  coordinate straight at the current `document_id` (never at another old
  slug). `GET /documents/{category}/{slug}` only consults `slug_redirects`
  when the direct lookup 404s — a real document at that exact route always
  wins. The `docs_get` MCP tool surfaces `redirected_from` back to the model so
  it can stop referencing the stale route.
- **No content filtering — an explicit, documented decision, not an
  oversight.** Unlike `POST /memories`, `cerebro-docs` accepts any content: a
  runbook or infra note sometimes legitimately needs to show a connection
  string shape or a placeholder secret. The security implication (a backup
  dump may therefore contain real secrets pasted in by mistake) is handled at
  the backup-file-permissions level (`cerebro backup` writes `0600`,
  best-effort on Windows), not by filtering document content.
- **Strict input validation.** All write-request models inherit `StrictIn`
  (`ConfigDict(extra="forbid")`) — an unknown field in a request body is a 422,
  never silently ignored. Without this, a client typo (e.g. sending `content`
  instead of `body` in a section patch) would silently fall through to a
  field's default and could wipe content — the same "never guess, always
  error" philosophy as slug collisions and ambiguous headings.

**Write limits.** `content` up to 1,000,000 characters and `title` up to 500 on create,
replace and section patch (checked on the resulting document). Reads are not limited. Section
parsing is linear in the document size.

### 2.3 `cerebro-flows`

**Responsibility**: a "traffic light" execution engine for step-by-step
procedures defined in YAML. It is a sequencing/information service, not an
orchestrator — the model still performs the real actions (via its own tools);
`cerebro-flows` only controls what the model is allowed to see next and blocks
progress past unapproved checkpoints.

**Data model** (`db/migrations/001_init.sql`):

| Table | Purpose | Notable columns |
|---|---|---|
| `flow_categories` | Namespace *and* the human-readable id prefix for its flows (`code`, e.g. `INC` → `INC-22`). Independent of `cerebro-docs`' `categories` — no FK/join across schemas. | `slug`, `code` (both unique), `name`, `description` |
| `flow_definitions` | A flow's identity. The YAML itself never lives here — only a pointer to its current version. | `category_id` FK, `code` (human-readable id, unique), `status` (`active`\|`archived`), `current_version INT` |
| `flow_definition_versions` | Full YAML snapshot per version — same pattern as `document_versions`. A run stays anchored to the version it started with. | `definition_id` FK, `version_number`, `yaml_content`, unique `(definition_id, version_number)` |
| `flow_runs` | The *immutable* header of one execution — which definition/version it started with, how it ended. The mutable pointer (current step) lives in Redis, not here. | `run_id`, `definition_id` FK, `definition_version INT`, `status` (`in_progress`\|`completed`\|`aborted`) |
| `flow_run_events` | Append-only audit trail, one row per real transition, written **at the moment it happens** (not only at the end) — survives even if the run is abandoned and its Redis TTL expires. | `run_id` FK (`ON DELETE CASCADE`), `event_type`, `step_id`, `payload JSONB` |
| `api_tokens` | Exact mirror of `cerebro-docs`', `allowed_categories` over flow categories. | see §4 |

**Notable design decisions** (see also §5 for the full protocol):

- **The model never sees the whole procedure.** `flow_start`/`flow_next`
  reveal exactly one step (or, for a `parallel_group`, its sibling steps
  together) per call. This is the entire point of the "traffic light" name:
  "the model shouldn't skip a checkpoint" becomes "the model cannot see the
  next step until it clears the current one," a structural guarantee instead
  of a behavioral request.
- **Redis holds only the mutable pointer; Postgres is re-read on every step.**
  `flow_run:<run_id>` in Redis is `{flow_code, definition_id,
  definition_version, current_step_id, status, pending_checkpoint,
  last_activity_at}` with a *sliding* TTL (`FLOW_RUN_TTL_HOURS`, default 72,
  renewed on every `flow_next`/checkpoint call). The full parsed definition is
  **never cached** — `engine.py` reloads and re-validates the YAML from
  `flow_definition_versions` on every single call. This keeps Redis a pure
  ephemeral cache: if a run's Redis key expires from inactivity, its identity
  and audit trail (`flow_runs`/`flow_run_events`) still exist in Postgres —
  `get_run_state`/`_require_pointer` distinguish "expired, but the run is
  still `in_progress` in Postgres" (a specific error message suggesting
  `flow_start` again) from "genuinely doesn't exist" from "already
  `completed`/`aborted`".
- **A synthetic first step for prerequisites.** If a flow's YAML declares a
  `tools:` list, `flow_start` doesn't jump straight to `entry` — it first
  returns a synthetic step with `id: "__prerequisites__"` and
  `tools_required`. The *check itself* is the model's job (try `ToolSearch`,
  flag it to the user if something is genuinely missing) — the server only
  forces this step to appear first in the protocol; it does no tool
  introspection of its own.
- **The "Norway problem" is explicitly disabled in the YAML parser**
  (`schema.py`, `_FlowYamlLoader`): standard YAML 1.1 resolves bareword `yes`
  /`no`/`on`/`off` to booleans, which would silently corrupt a `decision`
  step's `branches` keyed `"yes"`/`"no"` (the single most natural naming for a
  yes/no decision). The loader strips those implicit boolean resolvers while
  keeping `true`/`false` intact (used deliberately for `terminal`/
  `checkpoint.required`).
- **Step shape is validated per type**, via a pydantic `model_validator`:
  `type: decision` *requires* `branches` (and forbids `next`); any other type
  forbids `branches`; `type: delegate` requires the `delegate` block (any
  other type forbids it); `terminal: true` forbids both `next` and `branches`.
- **Referential integrity is checked at save/validate time, not at run time.**
  `FlowDefinitionSchema._referential_integrity` checks: no duplicate step ids,
  `entry` exists, every `next`/`branches.*`/`checkpoint.on_reject` target
  exists, every `parallel_group`'s member steps share the exact same `next`
  target (so a parallel fan-out has one unambiguous rejoin point), every
  `rules[].applies_to` references a real step id, and at least one step has
  `terminal: true`. All failures raise `InvalidFlowSchemaError` naming the
  specific step/field — this is what `POST /flows/validate` (and the
  `flow_validate` MCP tool) exists for: iterating on authoring errors one at a
  time instead of guessing.
- **A checkpoint blocks `flow_next` until explicitly resolved.** If the
  *current* step has `checkpoint.required: true` and it hasn't been approved,
  `advance()` raises `CheckpointPendingError` (409) rather than silently
  proceeding. `flow_approve_checkpoint`/`flow_reject_checkpoint` are separate,
  deliberate tool calls — never a parameter `flow_next` could be called with
  "out of habit" — the same criterion applied to `memory_forget`/
  `docs_archive` elsewhere in the ecosystem: the highest-consequence action in
  a flow should never be reachable by accident. Rejecting a checkpoint doesn't
  stop the run — it jumps to `checkpoint.on_reject`'s target step (e.g. "redo
  this step" or "go back to review"), logged as `checkpoint_rejected`.
- **`abort` is irreversible and distinct from a rejected checkpoint.** A
  rejected checkpoint reroutes the flow; `flow_abort` ends it (`status:
  'aborted'`) and can only be called on an `in_progress` run.

### 2.4 `cerebro-clients`

**Responsibility**: the *only* code shared between `cerebro-mcp` and
`cerebro-cli` beyond simple imports — thin, synchronous `httpx.Client`
wrappers (`MemoryClient`, `DocsClient`, `FlowsClient`, `PlannerClient`, `HooksClient`, `AuthClient`), one method per HTTP
endpoint, doing payload translation and nothing else. This is a deliberate,
narrow exception to "duplicate rather than couple": `cerebro-cli` and
`cerebro-mcp` are two *transports* over the exact same calls, unlike
memory/docs/flows, which are different domains and duplicate their `auth.py`
on purpose (see §4).

- **`base.py`** (`BaseClient`): wraps `httpx.Client` with the `Authorization:
  Bearer` and `X-Agent-Name` headers baked in at construction, and translates
  errors into exactly two types — `CerebroAPIError` (status ≥ 400; carries
  `status_code` and `detail`, parsed from the server's `{"detail": ...}` JSON
  body when possible) and `CerebroConnectionError` (network-level failure:
  DNS, connection refused, timeout). It never swallows an error silently, and
  it never does its own retries or "friendly" translation — that belongs to
  the presentation layers above it. A `transport` constructor parameter exists
  purely as a test seam (`httpx.MockTransport`), not production configuration.
- **`config.py`**: resolves base URLs/tokens/agent name from environment
  variables with an explicit precedence order per client. For
  `MemoryClient` only, a legacy fallback to `KNOWLEDGEOS_API_URL`/
  `KNOWLEDGEOS_API_TOKEN`/`KNOWLEDGEOS_AGENT_NAME` is preserved — those are
  variables a user's environment may already have set from before this SDK
  layer existed, and the migration explicitly asked not to break them.
  `cerebro-docs`/`cerebro-flows` are new services with no legacy variables to
  preserve, so they only read `CEREBRO_DOCS_URL`/`CEREBRO_FLOWS_URL`. All
  three share a single `CEREBRO_TOKEN` (the transversal-token model, §4) and
  `CEREBRO_AGENT_NAME`.

| Variable | Applies to | Fallback |
|---|---|---|
| `CEREBRO_MEMORY_URL` | memory | `KNOWLEDGEOS_API_URL` → `http://localhost:8005` |
| `CEREBRO_DOCS_URL` | docs | → `http://localhost:8006` |
| `CEREBRO_FLOWS_URL` | flows | → `http://localhost:8007` |
| `CEREBRO_PLANNER_URL` | planner | → `http://localhost:8009` |
| `CEREBRO_HOOKS_URL` | hooks | → `http://localhost:8011` |
| `CEREBRO_TOKEN` | all | `KNOWLEDGEOS_API_TOKEN` (memory only) → empty (no auth) |
| `CEREBRO_AGENT_NAME` | all | `KNOWLEDGEOS_AGENT_NAME` (memory only) → `cerebro-client` |

### 2.5 `cerebro-mcp`

**Responsibility**: a single stdio MCP server (`mcp`'s `FastMCP`) exposing all
three services as 36 tools, prefixed `memory_*` (10) / `docs_*` (13) /
`flow_*` (13) so the families never get confused. It is unified deliberately
because the MCP layer never had business logic of its own — it's a thin
adapter over HTTP either way, and talking to three APIs instead of one doesn't
couple the *backends* to each other (they still share no schema, no runtime
dependency); the coupling is contained in the presentation layer, which is
where it's cheap to pay. The accepted cost is a shared failure blast radius (a
bug in `docs_*` tools could, in principle, take down a stdio process also
serving `memory_*`/`flow_*` mid-conversation) — acceptable for a personal/small
ecosystem, and the kind of thing that would motivate splitting the MCP server
again if the ecosystem became multi-tenant/high-availability.

The full tool list:

| Family | Tools |
|---|---|
| `memory_*` | `memory_search`, `memory_remember`, `memory_update`, `memory_forget`, `memory_contexts`, `memory_create_context`, `memory_update_context`, `memory_delete_context`, `memory_stats`, `memory_link`, `memory_related`, `memory_timeline`, `memory_compact` |
| `docs_*` | `docs_create_category`, `docs_categories`, `docs_save`, `docs_get`, `docs_search`, `docs_list`, `docs_update`, `docs_patch_section`, `docs_delete`, `docs_archive`, `docs_unarchive`, `docs_list_archived`, `docs_history` |
| `flow_*` | `flow_create_category`, `flow_categories`, `flow_validate`, `flow_save`, `flow_get`, `flow_diagram`, `flow_list`, `flow_update`, `flow_delete`, `flow_start`, `flow_next`, `flow_approve_checkpoint`, `flow_reject_checkpoint`, `flow_abort`, `flow_archive` |
| `planner_*` | `planner_projects`, `planner_tasks`, `planner_create_project`, `planner_update_project`, `planner_stage`, `planner_add_task`, `planner_update_task`, `planner_delete` |
| `hooks_*` | `hooks_list`, `hooks_save`, `hooks_run`, `hooks_delete`, `hooks_script` |
| (cross-module) | `content_size` |

Notable behavior beyond a pure pass-through:

- **`content_size` is the only tool spanning modules.** `content_size(module?, scope?, top=10)`
  calls `GET /size` of one module or of all of them; `scope` (a context, category or project) requires
  `module`. A module the token cannot access is answered as `{"error": "No access: ..."}` in its
  own key without failing the others, and zero-valued and empty fields are dropped.

- **Every tool converts exceptions to `{"error": "..."}`.** Three helper
  functions (`_connection_error_message`, `_auth_error_message`,
  `_http_error_message`) format `CerebroConnectionError`/`CerebroAPIError`
  consistently per-service, so a model always gets an actionable message
  ("cerebro-docs API returned 404: ...") instead of a stack trace.
- **`memory_search` auto-resolves ambiguity across calls.** The server keeps a
  single process-memory slot, `_last_disambiguation_id` — deliberately *not* a
  stack/history, just enough to bridge "an ambiguous search" → "the next
  search from the same agent with an explicit `context`". If `memory_search`
  comes back `mode="ambiguous"`, the response carries the candidate contexts
  and shortened evidence for the model to decide or ask the user; if
  the *next* `memory_search` call passes an explicit `context`, the server
  infers that's how the ambiguity was resolved and automatically calls `POST
  /disambiguations/{id}/resolve` — no separate tool call needed from the model
  — which in turn grows `context_preferences` so similar queries resolve
  faster next time.
- **Answers are kept small.** Every tool is registered through `_tool`: its
  description is the dedented docstring (keep it to what changes how the tool
  is called; longer guidance goes in `skills/cerebro`) and `structured_output`
  is off, so there is no `outputSchema` or `structuredContent` repeating the
  text. `memory_search`/`memory_related`/`memory_timeline` pass memories
  through `_compact_memory` (no empty or bookkeeping fields, one date), and an
  ambiguous search states each thing once, with evidence cut to 200
  characters.
- **Listings and writes answer with summaries.** `docs_list`, `docs_search`,
  `docs_list_archived` and `flow_list` request `view=summary`; `docs_save`,
  `docs_update`, `docs_patch_section`, `docs_archive`, `docs_unarchive`,
  `flow_save` and `flow_update` drop `content`/`yaml_content` from the API's
  answer and report `size_chars`. Only `docs_get`, `flow_get` (and
  `docs_history` with `version`) carry bodies.
- **Long documents are not loaded whole by default.** `docs_get` without
  `section`/`full` asks for the outline first and fetches the content only when
  the document has at most 12,000 characters or no headings; `docs_history`
  lists versions with `view=summary`.
- **`docs_get` surfaces stale-route warnings.** If a document is only found via
  `slug_redirects` (not a direct hit), the tool's response carries an alert
  telling the model to stop using the old route and correct it wherever it was
  saved.

Startup: `python -m cerebro_mcp.server`, or the console entry point
`cerebro-mcp` (`cerebro_mcp.server:main`, `mcp.run(transport="stdio")`).
Requires all three APIs reachable at the URLs above.

### 2.6 `cerebro-cli`

**Responsibility**: a single CLI (`cerebro`) mirroring the MCP server's
structure — per-module subcommands (`cerebro memory ...`, `cerebro docs ...`,
`cerebro flow ...`) plus ecosystem-level commands with no module prefix
(`cerebro backup`, `cerebro restore`, `cerebro token create/revoke`). Built
entirely on `cerebro-clients`, so it takes exactly the same HTTP path as the
MCP server — no parallel implementation of any API call.

- **Interactive layer** (`interactive.py`, Phase 1A, `rich` + `questionary`):
  does **not** duplicate the command tree. It walks the `argparse` tree built by
  `main.py` to draw menus (`cerebro` → main menu, `cerebro <module>` → submenu)
  and, for a leaf command, parses the partial line with every required
  argument temporarily relaxed to find what is missing and prompt for it; the
  completed argv then goes through the normal `parse_args` → `args.func(args)`
  path, so scripted and interactive use cannot drift. Prompts happen only with a
  TTY on stdin **and** stdout and without `--no-interactive` /
  `CEREBRO_NO_INTERACTIVE`. Without a valid session (`tokens.session_state()`:
  `none`/`expired`/`valid`; `CEREBRO_TOKEN` counts as valid) only login is
  offered.
- **Login/session** (`auth_commands.py`, `tokens.py`): `cerebro login --user`
  (password from prompt, `--password-stdin`, `CEREBRO_PASSWORD` or inline
  `--password=`) calls `POST /auth/login/password`; `--token` keeps the old flow.
  `~/.cerebro/config.json` stores `token`, `kind` (`session`|`token`), `url`,
  `user`, `expires_at`. `cerebro logout` revokes a `session` server-side
  (`POST /auth/logout`, best effort) and always deletes the file. An expired
  saved session is reported before running any command.
- **`main.py`** wires an `argparse` tree: `memory` → `stats`/
  `export-disambiguations`/`import-markdown`/`token {create,list,revoke}`;
  `docs` → `category {create,list,rename,delete,export,import}`/`save`/`get`/`list`/
  `search`/`update`/`patch-section`/`delete`/`archive`/`unarchive`/`history`/
  `import-markdown`/`stats`; `size` (`--module`, `--scope`, `--top`; tables, one `GET /size` per module); `flow` → `category {create,list,export,import}`/`validate`/
  `save`/`get`/`list`/`update`/`delete`/`stats` (note: **running** a flow is
  not a CLI concern — only a model does that, via `flow_*` MCP tools; the CLI
  only manages flow *definitions*). Shared, module-less subcommands: `backup`,
  `restore`, `token create`/`token revoke`.
- **Cross-cutting ("transversal") tokens** (`tokens.py`,
  `shared_commands.cmd_backup`/token commands): `cerebro token create <name>
  --scopes ...` generates **one** secret (prefix `cbr_`, distinct from each
  service's own self-generated prefix — `kos_` for memory, `cbrd_` for docs,
  `cbrf_` for flows) and registers it independently in every service that
  accepts named tokens, via each service's `POST /tokens` with `value=<the
  same secret>`. **Partial-failure safety**: before the first registration
  attempt, the generated secret is persisted to a local file outside the repo
  (`~/.cerebro/pending-tokens/<name>.json`, directory `0700`/file `0600`,
  best-effort on Windows where `os.chmod` doesn't model the same bitmask) and
  only deleted once *every* service confirms success. If one service accepts
  the registration and another fails, re-running the exact same command reuses
  the *same* secret from that pending file — registration is idempotent by
  name+hash on the server side (`create_api_token`'s `UniqueViolationError`
  handling returns the existing row if the hash matches instead of raising),
  so retrying never produces two different secrets under one name, and never
  silently leaves the state half-done. `cerebro token revoke <name>` revokes
  in every service; a 404 in a service where it was already gone counts as
  success. `main()` warns on startup (via `warn_stale_pending_tokens`) about
  any pending file older than 24h, so a forgotten partial registration doesn't
  sit on disk indefinitely without anyone noticing — it never prints the
  plaintext secret in that warning, only the name and age.
- **`backup`/`restore`** (`shared_commands.py`): `cerebro backup` downloads
  `POST /backup` from `cerebro-auth` (admin-only) — a `pg_dump` of the whole
  shared Postgres instance, streamed straight from the server (`AuthClient.backup`
  → `BaseClient._stream_to_file`, no buffering the dump in memory, no JSON
  envelope) to a directory **outside the repo tree** by default
  (`../cerebro-backups/`, sibling of the repo) with `chmod 0600` on the output
  file. Because it goes through the API rather than `docker compose exec`, it
  works against any deployment the caller has an admin token for, not just a
  local checkout with Docker running — and because `cerebro-docs` content isn't
  filtered for secrets (§2.2), the dump file itself is still treated as
  sensitive. `cerebro restore <file>` is unchanged (local-only, no API
  counterpart yet): requires typed `yes` confirmation unless `--yes` is passed,
  then pipes the file into `psql` via `docker compose exec`.
- **`import-markdown`** reuses `cerebro_memory.markdown_importer` directly
  (pure parsing, no API calls in that module) and does the orchestration
  itself: search for near-duplicates, call `POST /memories`, handle 422s
  (credential rejections) gracefully, print a final report. This is why
  `cerebro-cli` depends on the `cerebro-memory` *package* (for its parser),
  not just `cerebro-clients` — see its `pyproject.toml`.

---

## 3. API reference

Method/path/scope tables below are transcribed directly from each service's
`api.py` route decorators — not from a design doc — so they reflect exactly
what's implemented. "Scope" is the `require_scope(...)` dependency guarding
the route; `admin` does **not** imply `read`/`write`.

### 3.1 `cerebro-memory`

| Method | Path | Scope | Purpose |
|---|---|---|---|
| GET | `/health` | none | DB connectivity check, no auth |
| POST | `/tokens` | admin | create a named token (`name`, `scopes`, `allowed_contexts?`, `value?`) |
| GET | `/tokens` | admin | list tokens (no hashes/plaintext) |
| DELETE | `/tokens/{name}` | admin | revoke a token by name |
| POST | `/contexts` | write | create a context (`slug`, `name`, `kind`, `description?`) |
| GET | `/contexts` | read | list contexts (filtered to `allowed_contexts`) |
| DELETE | `/contexts/{slug}` | admin | delete a context; 409 if it has memories unless `?force=true` (cascades hard-delete of its memories + their edges) |
| POST | `/contexts/{slug}/archive`, `/unarchive` | write | creator or admin; an archived context takes no new or changed memories or edges (409) and is left out of listings, unnamed searches and stats (`include_archived`). A context past its `expires_at` (set with `expires_at` or `expires_in_days` on `POST`/`PATCH /contexts`, creator or admin) counts as archived since that date, computed when read; restoring it makes it permanent |
| POST | `/memories` | write | create a memory; rejects credential-looking content (422); `short_term` (7 days), `expires_in_days` or an exact `expires_at` (with time zone, in the future) set the expiry |
| GET | `/memories/search` | read | hybrid retrieval: `q`, `context?`, `scope?` (`auto`\|`all`\|`<slug>`, default `auto`), `type?`, `limit?` (1–50, default 5), `include_superseded?`, `expand?`; expired memories are left out unless `include_expired` (also on `/memories`, `/timeline` and `/related`) |
| PATCH | `/memories/{id}` | write | creates a new version and supersedes the old one (never edits in place); `expires_in_days` or `expires_at` change the expiry, `null` makes it permanent |
| DELETE | `/memories/{id}` | write | `?hard=false` (default) archives; `?hard=true` hard-deletes (cascades edges) |
| GET | `/contexts/{slug}/compaction` | read | active memories the caller may write, oldest first, in batches (`limit`, `after`, at most 12,000 characters); the first one lists compactions that can be undone |
| POST | `/contexts/{slug}/compaction` | write | `{summaries:[{content,type,title?,importance?,replaces}], dry_run}`: summaries replace memories in one transaction (originals `superseded`); one owner per summary |
| GET | `/contexts/{slug}/compaction/{id}` | read | portal-only (client `get_compaction`, no MCP or CLI mirror): each summary with the memories it replaced, those the caller can read; 409 once undone |
| POST | `/contexts/{slug}/compaction/{id}/undo` | write | restores the originals and archives the summaries; 409 if already undone or a summary changed |
| POST | `/memories/{id}/edges` | write | create an edge `{to_memory, relation, note?}`; 422 bad relation/self-link, 404 missing endpoint, 409 duplicate triple |
| DELETE | `/memories/{id}/edges/{edge_id}` | write | delete an edge (must touch `{id}`) |
| GET | `/memories/{id}/related` | read | 1-hop neighbors (both directions) + virtual supersedence chain; `relation?` filter |
| GET | `/timeline` | read | `episodic`/`decision` memories by effective date; `context?`, `from?`, `to?`, `limit?` (default 50) |
| POST | `/disambiguations/{id}/resolve` | write | resolve a pending Context Engine disambiguation (404 if it is not the caller's to see), grows the caller's `context_preferences` |
| GET | `/disambiguations/export` | admin | raw disambiguation dataset (`resolved_only?`) for local-classifier training data |
| GET | `/stats` | read | memories by context/status, disambiguation counts, learned preferences, all through the ownership gate |
| GET | `/size` | read | characters per context (active count and chars, archived/superseded chars) and totals; `context?`. Visibility as in `GET /memories` |

### 3.2 `cerebro-docs`

| Method | Path | Scope | Purpose |
|---|---|---|---|
| GET | `/health` | none | DB connectivity check, no auth |
| GET | `/stats` | read | counts of categories/documents/versions |
| GET | `/size` | read | characters per category (active and archived documents, version history), totals and the `top` largest active documents; `category?`, `top?` (1-50, default 10). Visibility as in `GET /documents`, ownership gate on version history too |
| POST | `/tokens` | admin | create a named token (`allowed_categories?` instead of contexts) |
| GET | `/tokens` | admin | list tokens |
| DELETE | `/tokens/{name}` | admin | revoke a token |
| POST | `/categories` | write | create a category (`slug`, `name`, `description?`, `hidden?`, `locked?`) |
| GET | `/categories` | read | list categories (filtered to `allowed_categories`); `hidden` ones only with `include_hidden=true` (default `false`) |
| PATCH | `/categories/{slug}` | write | creator or admin only (403); rename/edit (incl. `hidden`); registers slug redirects for its documents if the slug changes; 409 if `locked` and trying `hidden=false` |
| DELETE | `/categories/{slug}` | admin | 409 if it has documents unless `?force=true` (cascades documents + their versions) |
| POST | `/categories/{slug}/archive`, `/unarchive` | write | creator or admin; no document can be created or edited in it (409); naming it still lists its documents |
| GET | `/categories/{slug}/export` | read | `.zip` of the category: `category.json` and one file per document the caller can read (current versions, nothing archived); 404 for a category the caller is not told about, 413 over the limits |
| POST | `/categories/import` | write | raw `.zip` body; `slug?`, `name?`, `existing` (`skip` default, `replace` only what the caller owns), `dry_run`; one transaction, per-item report; never modifies an existing category; `transfer.py` caps and validates the file |
| POST | `/categories/{slug}/export-link`, `/categories/import-link` | read, write | temporary link (`links.py`): single use, 10 minutes, only the secret's hash is stored with the caller's token hash |
| GET, PUT | `/transfers/{token}` | none | download or upload through such a link; the caller is resolved and authorized again; paths are redacted from Caddy and uvicorn logs |
| POST | `/documents` | write | create a document (`title`, `content`, `category`, `slug?`); 409 on slug collision in that category |
| GET | `/documents/{id}/versions` | read | full version history, most recent first, read-only; `view?` (`summary`: `size_chars` instead of `content`), `version?` (only that one) (registered before the `{category}/{slug}` route to avoid ambiguity) |
| GET | `/documents/{category}/{slug}` | read | read by exact route; falls back to `slug_redirects` if no direct match; `view?=outline` (headings and sizes, no `content`) or `section?` (only that section; 404 missing, 409 duplicated) |
| GET | `/documents` | read | list `status=active`, `updated_at desc`; `category?`, `q?` (full-text: accents and Spanish inflections ignored; falls back to at least half of the words when no document has them all, unless it uses quotes, `-word` or `or`), `limit?` (1–100, default 20), `offset?`, `view?` (`full`, default, or `summary`: no `content`; `size_chars` and `excerpt`, via `ts_headline` on the returned page when `q` is given) |
| GET | `/documents/archived` | read | same shape (`view?` included), `status=archived`, dedicated listing |
| PATCH | `/documents/{id}` | write | full replace (can move category); snapshots the old version first |
| PATCH | `/documents/{id}/section` | write | partial patch by heading (`operation`: replace/append/insert_after/insert_before/delete) |
| POST | `/documents/{id}/archive` | write | soft-delete (reversible) |
| POST | `/documents/{id}/unarchive` | write | reverse an archive |
| DELETE | `/documents/{id}` | write | hard delete (cascades version history) — irreversible |

### 3.3 `cerebro-flows`

| Method | Path | Scope | Purpose |
|---|---|---|---|
| GET | `/health` | none | DB **and** Redis connectivity check, no auth |
| GET | `/stats` | read | counts of categories/flows/runs |
| GET | `/size` | read | characters of flow YAML per category (current and older versions), totals and the `top` largest flows; `category?`, `top?` (1-50, default 10). Visibility as in `GET /flows` |
| POST | `/tokens` | admin | create a named token (`allowed_categories?` over flow categories) |
| GET | `/tokens` | admin | list tokens |
| DELETE | `/tokens/{name}` | admin | revoke a token |
| POST | `/categories` | write | create a flow category (`slug`, `code`, `name`, `description?`) |
| GET | `/categories` | read | list categories |
| PATCH | `/categories/{slug}` | write | creator or admin only (403); portal-only: edit `name`/`description` (slug and code are immutable; empty description clears it) |
| DELETE | `/categories/{slug}` | admin | portal-only: 409 while the category has flows unless `?force=true`, which cascades to its flows, versions and runs |
| POST | `/categories/{slug}/archive`, `/unarchive` | write | creator or admin; archives a flow category (409 on new or changed flows and new runs) |
| GET | `/categories/{slug}/export` | read | `.zip` of the category: `category.json` and one file per flow the caller can read (current versions, nothing archived); 404 for a category the caller is not told about, 413 over the limits |
| POST | `/categories/import` | write | raw `.zip` body; `slug?`, `name?`, `code?`, `existing` (`skip` default, `replace` only what the caller owns), `dry_run`; one transaction, per-item report; never modifies an existing category; `transfer.py` caps and validates the file |
| POST | `/categories/{slug}/export-link`, `/categories/import-link` | read, write | temporary link (`links.py`): single use, 10 minutes, only the secret's hash is stored with the caller's token hash |
| GET, PUT | `/transfers/{token}` | none | download or upload through such a link; the caller is resolved and authorized again; paths are redacted from Caddy and uvicorn logs |
| POST | `/flows/{code}/archive`, `/unarchive` | write | creator or admin; archive or restore one flow (`flow_definitions.status`); runs in progress continue or abort |
| POST | `/flows/validate` | write | validate YAML without saving it — returns the specific error |
| POST | `/flows` | write | create a definition (`category`, `yaml_content`, `code?`, auto-generated if omitted) |
| GET | `/flows/{code}` | read | full current-version YAML |
| GET | `/flows/{code}/diagram` | read | Mermaid flowchart of the complete definition (`format=mermaid`, `version?`); generated by `cerebro_flows/diagram.py` (task rectangle, decision diamond with labelled branches, delegate subroutine with `parallel_group` boxed, terminal stadium, thick border + dotted `rejected` edge for checkpoints) |
| GET | `/flows/{code}/references` | read | `cerebro-docs://` URIs the current definition points at (`metadata.references`, delegate `prompt_ref`); portal-only |
| GET | `/flows/browse` | read | portal-only: paginated/sortable/searchable list with `total`; `status=archived` lists only the flows archived one by one (not those of archived categories) |
| GET | `/flows/{code}/versions` | read | portal-only: every saved version, newest first |
| GET | `/runs` | read | runs with live position (`current_step_id`, `awaiting_approval`, `expired`), for the portal and `cerebro-clients` (`browse_runs`); `status`, `awaiting`, `flow`, `category` filters and `q`, a case and accent insensitive substring of the flow code, the flow name or the run id (`unaccent`, migration `006_unaccent.sql`). It narrows what the caller can already see and the totals follow it; no MCP or CLI mirror |
| GET | `/runs/{run_id}/events` | read | portal-only: the run's audit trail |
| GET | `/flows` | read | list definitions (`category?`, `limit?`, `offset?`, `view?`: `summary` omits `yaml_content`, adds `size_chars`) |
| PATCH | `/flows/{code}` | write | replace the YAML — creates a new version; in-progress runs keep the version they started with |
| DELETE | `/flows/{code}` | write | delete (cascades versions + runs) |
| POST | `/flows/{code}/start` | write | start a run → `{run_id, status, step}` |
| POST | `/runs/{run_id}/next` | write | advance to the next step; body `{decision?}` if the current step is a decision |
| POST | `/runs/{run_id}/approve-checkpoint` | write | approve the current step's checkpoint |
| POST | `/runs/{run_id}/reject-checkpoint` | write | reject it — jumps to `checkpoint.on_reject` |
| POST | `/runs/{run_id}/abort` | write | abort an in-progress run — irreversible |
| GET | `/runs/{run_id}` | read | current state of a run |

---

### 3.3.1 `cerebro-planner`

Projects, each with ordered stages, each with tasks. Progress (done/total), the current stage (first not done)
and a stage's state (`done`: it has tasks and all are done; `in_progress`: some task is in progress, blocked or
done; `pending` otherwise) are derived on every read from the tasks the caller can see. `memory_context` and
`docs_category` are slugs kept as text. Scope of a token or group:
`module_scopes.planner.projects`. A project is a container (creator or admin changes it and its stages);
tasks are content under the owner gate. A project can be archived and restored; while archived, its stages and
tasks are not created or edited. Dates used by `due` and `overdue` come from the caller's `today` query
parameter (UTC when missing); `this_week` is today to Sunday. Every status change is kept in
`task_status_history` with `started_at`/`completed_at`, for later reports; nothing reads it yet. No logs or
activity endpoint.

**Project spaces.** `POST /projects` without `memory_context` / `docs_category` creates a context and a category
named after the project (slug = the project's, `-2`, `-3`... if taken; never an existing one, nor one a group
still names) and records `owns_memory_context` / `owns_docs_category`. A given slug only links an existing one
that the caller can see (`404` otherwise), and a link has no effect on its permissions or life. Archiving and
restoring the project does the same to what it owns. `DELETE /projects/{slug}` (creator or admin) permanently
deletes it with all memories, documents and versions, also for a creator who is not an admin; without `force`
it is a `409` stating how many tasks, memories and documents would go and how many others created, and
`GET /projects/{slug}/deletion-preview` returns the same numbers. A token limited by its own modules, contexts
or categories cannot delete content outside them (`403`). `PATCH` cannot replace or remove an owned one
(`409`). Projects that existed before keep theirs as links. Access inside is described in §4.

| Method | Path | Scope | Purpose |
|---|---|---|---|
| GET | `/health` | none | database check |
| GET | `/stats`, `/size` | read | counts; characters per project and the largest tasks |
| POST, GET | `/projects` | write, read | create (with optional `stages`); list with progress and current stage (`include_archived`, `limit` up to 100, `offset`) |
| GET, PATCH, DELETE | `/projects/{slug}` | read, write | read; edit (creator or admin); delete (`force` when it has tasks, memories or documents) |
| GET | `/projects/{slug}/deletion-preview` | read | what deleting would delete (creator or admin) |
| POST | `/projects/{slug}/archive`, `/unarchive` | write | creator or admin |
| POST | `/projects/{slug}/stages` | write | add a stage (creator or admin) |
| PATCH, DELETE | `/projects/{slug}/stages/{stage_id}` | write | edit or reorder; delete (`force` when it has tasks) |
| GET | `/projects/{slug}/board` | read | tasks in one column per status (`stage`, `limit` per column) |
| GET | `/projects/{slug}/stages` | read | stage view with tasks |
| GET | `/timeline` | read | dates of every listed project (or `project`, archived or not) with its stages and tasks, and what the token may edit; up to 5000 tasks (`truncated`). The portal's Timeline |
| POST | `/projects/{slug}/tasks` | write | create a task (current stage by default) |
| GET | `/tasks` | read | tasks across projects (`project`, `stage`, `status`, `due`), soonest due first; `order=manual` for the caller's own order, `order=board` for each project's |
| GET, PATCH, DELETE | `/tasks/{task_id}` | read, write | read, edit, delete |
| POST | `/tasks/{task_id}/move` | write | place above `before_id` or at the end, changing the status when one is given |
| POST | `/tasks/{task_id}/rank` | write | place it among the caller's own tasks; the task itself does not change |

### 3.3.2 `cerebro-hooks`

A server-side scheduler. A hook is a webhook (method, URL, headers, body, timeout, 0-3 retries) or a command (a
command line, or a stored `.sh` script with arguments), with either `run_at` (once) or a 5-field `cron`, in an IANA
time zone. Administrators only, reads included; writes, tests and runs need `write`.

**Scheduling.** Each API process runs a scheduler (`scheduler.py`). A due hook is claimed with `FOR UPDATE SKIP
LOCKED` and its `next_run_at` moved in the same transaction; a partial unique index allows one running run per hook.
The next time is computed from now, so after downtime an overdue hook runs once. Runs are background tasks, at most
`HOOKS_MAX_CONCURRENT` per process, with a heartbeat: a run that stops sending it is marked failed. DST follows cron
(`cron.py`): a fixed-hour schedule moves a skipped time past the jump and runs a repeated time once; a schedule whose
hour field starts with `*` follows real time.

**Secrets.** Header values marked secret are encrypted with Fernet (key derived from `HOOKS_SECRET_KEY`), never
returned or logged, redacted from stored answers, and dropped on a redirect to another origin.

**Runner.** `runner/` is a separate image with no cerebro code, in the compose profile `hooks-runner`. It shares
the network `hooks-runner` with the hooks API only, takes jobs over HTTP with `HOOKS_RUNNER_SECRET`, runs as uid
10001 with a read-only root, a tmpfs work directory, no capabilities, `no-new-privileges` and memory, pid and CPU
limits. Each job gets its own process group and directory and a clean environment; the group is killed at the time
limit and when the caller hangs up. Limits: jobs share one uid, and the runner has outbound network access, the LAN
included.

| Method | Path | Scope | Purpose |
|---|---|---|---|
| GET | `/health` | none | database check |
| GET | `/stats`, `/runner` | read | counts and failures of the last 24 h; whether commands can run |
| POST | `/schedule/preview` | read | the next run times of a schedule |
| GET, POST | `/hooks` | read, write | list; create |
| POST | `/hooks/test` | write | run a definition once, saving nothing |
| GET, PATCH, DELETE | `/hooks/{hook}` | read, write | by name or id |
| POST | `/hooks/{hook}/run` | write | run now (`202`; `409` while running, `429` when busy) |
| GET | `/hooks/{hook}/runs`, `/hooks/{hook}/runs/{run_id}` | read | history; one run with its output |
| GET, POST | `/scripts` | read, write | list; upload |
| GET, PUT, DELETE | `/scripts/{script}` | read, write | read; replace; delete (`409` while a hook uses it) |

### 3.4 Logs endpoints (portal)

`GET /memory/logs` (reads `audit_log`) and `GET /flows/logs` (reads `flow_run_events` joined with runs and definitions) are admin-only (`require_admin()`), return `{items, next}` newest first and paginate by keyset: pass the previous `next` as `before`. Memory pages by `id`; flows pages by `seq` (migration `004_run_event_seq.sql`), not by timestamp, because events written in one transaction share `created_at`. The portal's `/admin/logs` screen renders each source as raw lines; its sources live in `packages/cerebro-portal/src/lib/logs.ts`, so covering a new module means adding the endpoint and one entry there. Today `cerebro-docs` (only `document_versions`) and `cerebro-auth` record no logs, so they have no tab. No client/MCP/CLI mirror.

### 3.5 Portal backup screen

`/admin/backup` (admin only) calls `POST /auth/backup` with the session token and saves the response as a `.sql` file (`packages/cerebro-portal/src/lib/backup.ts`). The response is read as a Blob, so the whole dump sits in browser memory; for very large instances use `cerebro backup`, which streams to disk. Extraction only: no restore, no scheduling.

## 4. Auth model

### 4.1 Current model (implemented today)

Every endpoint except `/health` requires `Authorization: Bearer <token>`, in
all three services. There are two kinds of accepted credential, resolved by
each service's `get_principal()` FastAPI dependency into a `Principal`
dataclass (`name`, `scopes: frozenset`, `allowed_contexts`/`allowed_categories:
frozenset | None`, `is_root: bool`):

1. **The root token** — `Settings.api_token` from that service's `.env`
   (`API_TOKEN`). Compared with `secrets.compare_digest` (constant-time). Has
   all three scopes over every context/category, unconditionally, and has no
   row in `api_tokens` at all. Each service has its **own** root token — they
   are not the same value by default. Intended for bootstrap/yourself, not for
   handing to individual agents.
2. **Named tokens** — minted via each service's `POST /tokens` (or the CLI).
   Stored as `SHA-256(token)` in that service's own `api_tokens` table; the
   plaintext is shown exactly once, at creation, and can never be recovered
   (only revoked and re-created). Each has explicit `scopes` and an optional
   allow-list (`allowed_contexts`/`allowed_categories`, `NULL` = unrestricted).

Scope vocabulary (`VALID_SCOPES = ("read", "write", "admin")`), identical
across all three services:

| Scope | cerebro-memory | cerebro-docs | cerebro-flows |
|---|---|---|---|
| `read` | every `GET` except `/health` | same | same |
| `write` | create/update/delete of memories, edges, contexts (create), disambiguation-resolve | create/update/delete of documents, categories (create/edit) | create/update/delete of flow definitions, categories (create), everything in the execution engine |
| `admin` | `/tokens/*`, `GET /disambiguations/export`, `DELETE /contexts/{slug}` | `/tokens/*`, `DELETE /categories/{slug}` | `/tokens/*` |

**`allowed_contexts`/`allowed_categories` enforcement**, applied consistently
per service (three places in memory; write/read-by-exact-route + listing
narrowing in docs/flows). A token's own list applies on top of what the groups grant, also
when a group grants the whole module, and a `null` list in a token never widens it:

- An **explicit** out-of-scope target (e.g. `GET /memories/search?context=x`
  where `x` isn't allowed) is a hard `403`.
- **Listings with no explicit target** are silently narrowed to the allowed
  set — never a 403, the token just doesn't see what it can't access. In
  `cerebro-memory`'s `scope=auto` (Context Engine) this goes further: a
  disallowed context is dropped *before scoring even happens* — it can never
  win as auto-scope, never appear as an "ambiguous" candidate, and its
  name/description never leak to a restricted token.
- **Writes/reads-by-exact-id/route** on a resource whose context/category is
  outside the allow-list are `403`. A subtlety in `cerebro-memory` (documented
  in `api.py`): a lookup that resolves a context slug from a memory/edge id
  before checking `allowed_contexts` treats "not found" (slug is `None`) as
  *not* an authorization failure — the underlying 404 is left to surface on
  its own, so a restricted token can't use the 403-vs-404 distinction to probe
  whether something exists outside its allow-list.

**Token identity overrides the caller-supplied header.** The optional
`X-Agent-Name` header names the calling agent for `memory.source` /
`documents.created_by` / `audit_log.agent` (default `"unknown"`) — but a
*named* token's `name` always wins over it (it's the real, non-self-declared
identity backing that credential). Only the root token — which has no fixed
identity of its own — actually falls back to `X-Agent-Name`. A `source` sent with a memory never
replaces it: it is kept in `memories.client_source`.

**Names and limits.** A `user`-level account is only listed (and offered as search candidates) the
contexts and categories it created, holds content in or is granted by name; writing by exact slug is
not limited by it. A slug named by a group's access can only be created or renamed to by an admin, and
`POST /groups/{slug}/scopes` only adds slugs that exist. Searches are bounded (documents: 1000
characters and 50 words; memory: 2000 characters; 10 seconds per query), and a full list or version
history of more than one item answers 413 above 5,000,000 characters (`view=summary`).

**Token prefixes** (cosmetic but consistent, useful for recognizing a leaked
value's origin): `kos_` (cerebro-memory, legacy from `knowledgeos`), `cbrd_`
(cerebro-docs), `cbrf_` (cerebro-flows), `cbr_` (transversal tokens minted by
`cerebro token create`, §2.6).

**Auth is duplicated across all three services today, by design, not
oversight.** `cerebro_memory/auth.py`, `cerebro_docs/auth.py`, and
`cerebro_flows/auth.py` are near-identical files (the latter two are
byte-for-byte structural mirrors of each other; memory's differs only in
naming `allowed_contexts` vs `allowed_categories`). This is the same
"duplicate rather than couple" philosophy as `sections.py`'s heading parser:
each service stays independently deployable with zero runtime dependency on
its siblings for something as fundamental as authentication. The cost is
duplicated CRUD/validation code across three files, which is exactly what §4.2
below is meant to fix.

**Cross-cutting ("transversal") tokens are a client-side convenience, not a
server-side concept.** There is no shared token table today — `cerebro token
create` (CLI) generates one secret and registers it independently, via
`value=<secret>` on each service's own `POST /tokens`, so a single credential
works against every service without any of them knowing about the others (see
§2.6 for the partial-failure-safe mechanics).

### 4.2 Unified auth (`cerebro-auth`) — implemented

`cerebro-auth` owns the shared `cerebro_auth` schema (`users`, `groups`,
`user_groups`, `group_scopes`, `api_tokens`) and all identity management
(`/users`, `/groups`, `/tokens`, `/login`, `/login/password`, `/logout`,
`/backup`). memory/docs/flows/planner validate every request by **reading that schema
directly** (same Postgres, no network hop); they never write to it. Two
independent gates apply: what is visible (`allowed_modules` + `module_scopes`,
shaped by `access_level` `user`/`owner`/`admin`) and who owns it
(`owner_user_id`). See `CLAUDE.md` for the details. A token of a deactivated user
(`users.revoked_at`) is refused by every service.

**Administrators are never scoped**: every service gives `admin` every module and ignores `allowed_modules` and
`module_scopes`; `POST /tokens` refuses them for an admin. A service token is `owner` or `admin` (older `user`
ones keep working).

**The `user` level.** NULL `allowed_modules` on a token with a `user_id` (what a password
session has) means every module; `owner_filter` limits the person to what they created. A
service token (no `user_id`) always carries its modules (database `CHECK`), and memory is
the only service that would read NULL as "every module" without one.

**Read grants for `user`.** For each group of the person whose `group_scopes` allow the
module *and* name categories (`module_scopes.<docs|flows>.categories`), projects
(`module_scopes.planner.projects`) or contexts (`module_scopes.memory.contexts`), those slugs are readable whoever created the content
(`Principal.shared_categories` / `shared_contexts`, resolved per request, intersected with
the token's own list). A whole-module grant adds nothing. It widens reads only: get, list,
search, browse, versions (of someone else's document, only those saved in a shared
category), diagrams, references, redirects, runs and their events, timeline, related,
stats, size and activity. Changing, deleting, archiving, linking memories, starting a flow
and acting on a run still require ownership: `403` when the caller can read the thing,
`404` when not. Disambiguations and learned preferences stay personal. The grant is by
slug, so renaming a category takes it away until the group is updated.

**Hooks** are for administrators only (§3.3.2): no owner filter and no group grants, and a token whose module list
leaves out `hooks` is refused.

**Project spaces** widen **read and write** inside the context and category a planner project owns
(`contexts.project_slug`, `categories.project_slug`), for whoever can use that project: its creator, a member
of a group that has the planner module and names it, or an `owner` sharing a group with the creator
(admins need no rule). `get_principal` of memory and docs resolves them per request
(`Principal.space_contexts` / `space_categories`), so leaving the group ends it at once. The token must be able
to use the planner and that project; its own module, context and category limits still narrow, and `write` is
still required. Members may change and delete what others created and edit the container's name and
description; they cannot move someone else's document out, and nobody can archive, delete, expire or rename
the slug of an owned container through memory or docs (`409`). Nothing outside changes. Not covered: adding
content by exact slug is open to any account with the module, as for every container.

**Editing a context or category** (`Principal.may_modify`): `contexts`,
`categories`, `flow_categories` and planner `projects` record `created_by_user_id`. Their `PATCH`
is allowed to that user and to `access_level = 'admin'` (root included); group
`owner` access does not count. A caller who can see it but may not edit it gets
`403`; one whose scope excludes it, or a missing slug, answers as before. Rows
with no creator (older ones, or made by a token with no user) are admin-only.
Deleting stays admin-only (except what goes with a deleted project, above), and adding content is not editing.

**Learned scoping** in cerebro-memory (`disambiguation_log`,
`context_preferences`) has an `owner_user_id` and goes through the same
ownership filter as memories wherever it is read (scoring, `/stats`, resolve,
export). Weights visible from several owners are summed. Ownerless rows are
only visible to admin/root.

**Portal-only admin endpoints** (admin-gated, deliberately no client/MCP/CLI mirror,
same rationale as the portal-only endpoints of the other services):
`PATCH /users/{name}` (`email`, `access_level`, `active`; the name is immutable;
`active=false` sets `revoked_at`, which invalidates every token of the user; a
`409` refuses demoting or deactivating the **last active admin**), `GET /groups`
(each group with `members`, `allowed_modules`, `module_scopes`), `PATCH /groups/{slug}`
(rename), `DELETE /groups/{slug}` (memberships and scopes cascade; users stay) and
`DELETE /groups/{slug}/members/{user}`, and `PATCH /tokens/{id}` (`{active}`: sets or clears the reversible `disabled_at`, same secret; revoking via `DELETE /tokens/{name}` stays permanent and a revoked token answers `409`). Every service that reads `cerebro_auth.api_tokens` must also check `AND disabled_at IS NULL`. `GET /users` also returns each user's `groups`.
Users are never hard-deleted from the portal, only deactivated. The portal's
Users, Groups and Tokens screens (tokens: create with the secret shown once,
switch off, revoke; password-login session tokens hidden by default)
are built on these and on the existing `/users`, `/groups`, `/tokens` endpoints.

### 4.3 Password login (Phase 1A)

- **Storage**: `users.password_hash` holds an **argon2id** hash (`argon2-cffi`
  defaults, RFC 9106 low-memory profile; transparently re-hashed on login if the
  parameters change). NULL = token-only user. Length 10–256.
- **`POST /login/password`** `{name, password}` → `{name, access_level,
  allowed_modules, token, expires_at}`. The `token` is a **session token**: an
  ordinary `api_tokens` row named `session:<user>:<hex>` that inherits the user's
  access level and scopes and has `expires_at` (`SESSION_TTL_HOURS`, default 12; with `remember: true` it has **no expiry**,
  see below).
  Because it is a normal row, memory/docs/flows accept it with no new code path;
  the only change in them is `AND (expires_at IS NULL OR expires_at > now())`
  in their token lookup (expired = invalid, like revoked).
- **No user enumeration**: unknown user, revoked user, token-only user and wrong
  password return the same `401`, and a dummy hash is verified so timing does not
  reveal which case it was.
- **Attempt limits** (`throttle.py`, in memory, per process): an attempt is counted *before* the password is
  checked, so parallel requests cannot exceed a limit; `429` + `Retry-After` is answered before any check.
  `MAX_FAILED_ATTEMPTS` (5) per name and client address, `MAX_FAILED_ATTEMPTS_PER_ACCOUNT` (20) per name from any
  address (addresses that have signed in to it are exempt) and `MAX_FAILED_ATTEMPTS_PER_ADDRESS` (30) per public
  address, each for `LOCKOUT_MINUTES` (15). Unknown names are counted like existing ones. argon2 runs in a pool of
  4 threads. `users.failed_attempts`/`locked_until` (migration `002`) are no longer used.
- **Client address**: the first address of `X-Forwarded-For`, read from the right, that is not in `TRUSTED_PROXIES`.
  The gateway believes no incoming `X-Forwarded-For` unless `CEREBRO_TRUSTED_PROXIES` says so; then a shared private
  address is never limited across names.
- **`POST /users/{name}/password`**: admin sets anyone's; any other user may only
  change their own and must send `current_password` (verified with the same
  lockout). A change clears the lockout and revokes all the user's sessions, and deletes their OAuth refresh tokens
  and pending authorization codes. An admin changing their own password may omit `current_password`, but one that
  is sent is verified.
- **Sessions without expiry.** `POST /login/password` accepts `remember: true` (the CLI sends it; the portal does
  not). The session is minted with `expires_at = NULL`. Logout, a password change, revoking or disabling the token
  and disabling the user end it at once. OAuth refresh tokens have no expiry either (migration
  `006_non_expiring_sessions.sql`); the cleanup of old sessions keeps any row a refresh token still points to, so
  a later password change still reaches that connection. A saved login or refresh token that leaks stays valid
  until revoked. For the master user, a change of `ADMIN_USER` or `ADMIN_PASSWORD` (or their removal) closes its
  sessions and connections at the next start: `sync_master_credentials` compares them with an argon2 hash kept in
  `master_credentials` (migration `008`). The first start only records them.

- **`POST /logout`**: revokes the calling token if (and only if) it is a session;
  the root token and ordinary named tokens cannot be logged out.
- **Bootstrap**: existing users have no password; an admin (or the root token)
  runs `cerebro user set-password NAME`.
- **Session origin** (migration `007_session_origin.sql`): `api_tokens.origin` is `portal`, `cli`, `mcp` or NULL
  (unknown: sessions from before the migration, or a client that does not say). `POST /login/password` takes
  `origin` (`portal`|`cli`); `remember: true` without it counts as `cli` (older CLIs). OAuth sessions are `mcp`.
- **No MCP tool** exposes passwords, on purpose.
- Known limits: someone with several addresses can fill the per-account limit and keep a name from signing in from
  a new address. Without `CEREBRO_TRUSTED_PROXIES` behind a reverse proxy, every client shares the proxy's address,
  so anyone can block a name for everybody for 15 minutes.

---

### 4.3.1 Self-service account (`account.py`)

The portal's "My account" screen (`/account`, reached from the account menu; the gateway serves it as part of the
portal). The identity is always the one of the calling token; no route takes a user name. The root token and
service tokens have no account (`403`).

| Method | Path | Notes |
|---|---|---|
| GET | `/me` | `{name, email, access_level, groups, created_at, is_master}` |
| PATCH | `/me` | `{email}`; empty or `null` clears it. Format checked, unique ignoring case (`409`). Master: `403` |
| GET | `/me/sessions` | live sessions and OAuth connections: `{id, origin, created_at, expires_at, current}` |
| DELETE | `/me/sessions/{id}` | `204`; `404` for an unknown id or someone else's, `409` for the current one |
| DELETE | `/me/sessions` | closes everything but the caller's own session or connection; `{closed}` |

- A user's API tokens may read `/me` and `/me/sessions`; the three writes need a **session token**.
- An OAuth **connection** is its refresh token: `oauth_refresh_tokens.connection_id` (migration `007`) is kept
  across rotations and is the id listed, so a connector whose access token expired is still shown (with no expiry)
  and can be closed. Closing it revokes the access session and deletes the refresh token. A refresh revokes
  nothing else but expires the previous access session. Password changes, closes and OAuth token grants of one
  account are serialized with an advisory lock (`lock_account`), so a refresh in flight cannot outlive a close.
- The email is only stored and shown (and searched by admins); it is not used to sign in, by password or OAuth.
  It is **not verified**, uniqueness is enforced by `PATCH /me` only (no database constraint, and the admin
  `POST /users` and `PATCH /users/{name}` do not check it), and the `409` tells a signed-in user that an address
  is in use.

### 4.4 Master user (environment)

`ADMIN_USER` / `ADMIN_PASSWORD` define a master user that exists only in the environment (`passwords.py`: `master_configured`, `is_master_name`, `_check_master_password`). `password_login` checks it first: a constant-time comparison (`hmac.compare_digest`) against the configured password, then mints a normal session token `session:<user>:<hex>` with `user_id = NULL`, `access_level = 'admin'` and `allowed_modules = [memory, docs, flows]` (the token carries its own level because there is no user row; see the `api_tokens` CHECK constraints). Same 401 for any bad credential and the same attempt limits as any account. `POST /users` rejects the master's name with 409, and `set-password` finds no row to change: rotating means editing `.env` and restarting. Needs at least `MIN_PASSWORD_LENGTH` characters or it is treated as unset. Tests: `tests/test_master_user.py`.

### 4.5 Portal session lifecycle

`lib/auth.tsx` ends the session in three ways: a timer at `expires_at`, the unauthorized handler (any authenticated request answering 401, set from `lib/api.ts`), and a `storage` event when another tab clears or replaces `cerebro.session`. All three set `sessionEnded`, which the login screen shows as a notice; `logout()` clears it. `RequireAuth` redirects to `/login` with the current path in router state and `Login` returns there after sign-in (in-app paths only, never `/login` or `//…`). Login's own 401 is excluded (`auth: false`), so a wrong password is not reported as an expiry.

## 5. `cerebro-flows`: YAML schema and execution protocol

Submitted YAML (`validate`, create, update) may not use anchors or aliases, exceed 256 KB or
nest more than 64 levels (`validate_submitted_flow_yaml`); stored definitions are read without
these limits. Flow text is escaped as Mermaid entities in the diagram, and the portal allows
only text formatting in its labels (`lib/mermaidConfig.ts`).

### 5.1 Top-level YAML shape

Validated by `FlowDefinitionSchema` (`schema.py`, pydantic, `extra="forbid"`
throughout via `StrictModel`):

| Field | Type | Notes |
|---|---|---|
| `metadata` | object | `name`, `category`, `description?`, `author?`, `status?` (default `"active"`), `created_at?`, `updated_at?`, `references?` (list of `cerebro-docs://category/slug` URIs — resolved by whoever consumes the step, not by the engine) |
| `input` | object | `required`/`optional`: lists of `{name, type, description?}` |
| `output` | object | `type` (default `"object"`), `properties` (`dict[str, str]`) |
| `entry` | string | id of the first real step (must exist in `procedure`) |
| `procedure` | list of `Step` | the graph itself, see §5.2 |
| `rules` | list | `{id, rule, applies_to: [step ids]}` — free-text guidance scoped to specific steps |
| `tools` | list of string | tool names the model will need; drives the synthetic prerequisites step |
| `execution_policy` | object | `autonomy` (default `"guided"`), `confirmation_required` (list) |

Note that the flow's human-readable sequential id (`code`, e.g. `"INC-22"`) and
its version number are **not** part of this schema — they're assigned by the
server on save (`flow_definitions.code`, auto-incremented per category prefix
unless given explicitly; `flow_definition_versions.version_number`).

### 5.2 Step types

Every `Step` (`{id, type, description?, next?, branches?, terminal?,
checkpoint?, tools_allowed?, delegate?}`) has its shape enforced against its
`type` by a `model_validator`:

| `type` | Requires | Forbids |
|---|---|---|
| `task` | `next` (unless `terminal: true`) | `branches`, `delegate` |
| `decision` | `branches` (non-empty `dict[condition → next step id]`) | `next`, `delegate` |
| `delegate` | the `delegate` block (`{agent_type, prompt_ref?, parallel_group?}`) | `branches` |

`terminal: true` forbids both `next` and `branches` regardless of `type` — a
terminal step is a true dead end in the graph.

A `decision` step is never evaluated by the server — the *caller* reports
which branch was taken (`decision` field in `POST /runs/{id}/next`), and the
server validates it's one of the declared `branches` keys, raising
`InvalidDecisionError` (422) otherwise.

**Parallel delegation**: steps sharing the same `delegate.parallel_group`
value are returned *together* as a list (instead of one step object) when the
engine enters any of them, and referential-integrity validation requires that
every step in a `parallel_group` declares the exact same `next` — i.e. a
parallel fan-out must have one unambiguous rejoin point.

### 5.3 Checkpoints

`Checkpoint = {required: bool (default true), prompt: str, on_reject: str
(target step id)}`. When the *current* step (the last one revealed) has a
`checkpoint` and it hasn't been approved, `POST /runs/{id}/next` fails with
409 (`CheckpointPendingError`) until `approve-checkpoint`/`reject-checkpoint`
is called. Approving sets `pending_checkpoint = {step_id, approved: true}` on
the Redis pointer (consumed and cleared by the next successful `_enter_step`);
rejecting logs `checkpoint_rejected` and immediately transitions to
`checkpoint.on_reject`'s target — it does not require a second `next` call.

### 5.4 Storage split: Redis vs. Postgres

| Store | Holds | Lifetime |
|---|---|---|
| Redis (`flow_run:<run_id>`) | Only the mutable pointer: `current_step_id`, `pending_checkpoint`, `status`, timestamps | Sliding TTL (`FLOW_RUN_TTL_HOURS`, default 72h), refreshed on every transition; deleted immediately on `completed`/`aborted` |
| Postgres (`flow_runs`) | The immutable header: which definition/version started, final status/timestamps | Permanent |
| Postgres (`flow_run_events`) | Append-only, one row **per real transition**, written at the moment it happens | Permanent — this is the audit trail even if Redis's TTL expires on an abandoned run |

The full parsed YAML is **re-read and re-validated from Postgres on every
single call** (`_load_definition`) — it is never cached in Redis, so a
mid-flight run always sees the exact version it started with
(`flow_runs.definition_version`), and a Redis restart/eviction never loses
anything except the convenience of not having to call `flow_start` again (the
run's identity and history survive in Postgres regardless).

### 5.5 The execution protocol

The exact call sequence a caller (a model, via MCP tools, or any other client
of `cerebro-clients`' `FlowsClient`) must follow:

1. **`flow_start(code)`** → `{run_id, status: "in_progress", step}`. Save
   `run_id` — every subsequent call needs it.
2. If the definition declares `tools:`, the **first** `step` returned is
   always the synthetic `{"id": "__prerequisites__", "type": "prerequisites",
   "tools_required": [...]}`. The caller confirms it has those tools (trying
   `ToolSearch` for anything deferred) before calling `flow_next` — if
   something is genuinely missing, it should tell the user and *not*
   continue. There is no dedicated "prerequisites confirmed" call; the caller
   simply calls `flow_next(run_id)` once ready, which advances straight into
   `entry`.
3. **`flow_next(run_id, decision?)`** in a loop to advance. If the step just
   returned was `type: "decision"`, the *next* call must include `decision`
   set to one of its `branches` keys — the server never infers the condition.
   If the current step has an unresolved required checkpoint, this call fails
   (409) until step 4 happens.
4. If a step carries a `checkpoint`, call **`flow_approve_checkpoint(run_id)`**
   or **`flow_reject_checkpoint(run_id, reason)`** before the next
   `flow_next`. Approving unblocks the next `flow_next` call (which then
   proceeds to whatever the step's own `next`/`branches` say). Rejecting
   jumps straight to `checkpoint.on_reject`'s target step and returns it
   immediately — no extra `flow_next` call needed for that transition.
5. `status: "completed"` (with `step: null`) marks a successful end — reached
   automatically when `_enter_step` lands on a step with `terminal: true`.
   There is no free-text "end of flow" signal to recognize.
6. **`flow_abort(run_id, reason?)`** may be called at any point while
   `in_progress`, ending the run irreversibly (`status: "aborted"`) — distinct
   from a rejected checkpoint, which reroutes rather than ends.

| Tool / endpoint | HTTP | Effect on state |
|---|---|---|
| `flow_start` | `POST /flows/{code}/start` | creates `flow_runs` row + Redis pointer, enters prerequisites or `entry` |
| `flow_next` | `POST /runs/{run_id}/next` | advances the Redis pointer to `step.next` (or `branches[decision]`), logs `step_entered`/`decision_taken` |
| `flow_approve_checkpoint` | `POST /runs/{run_id}/approve-checkpoint` | sets `pending_checkpoint.approved=true`, logs `checkpoint_approved` |
| `flow_reject_checkpoint` | `POST /runs/{run_id}/reject-checkpoint` | logs `checkpoint_rejected`, immediately enters `checkpoint.on_reject` |
| `flow_abort` | `POST /runs/{run_id}/abort` | sets `flow_runs.status='aborted'`, logs `aborted`, deletes the Redis key |

---

## 6. The internal gateway (`gateway/`)

`gateway/Caddyfile` + the `gateway` service in `compose.yaml` (image
`caddy:2-alpine`, `full` profile, depends on every API being healthy).
Its only job is path-prefix routing to a single exposed port
(`CEREBRO_GATEWAY_HOST_PORT`, default 8080):

```caddyfile
:80 {
	handle /health { respond "cerebro gateway: ok" 200 }

	# canonical prefix: /api/<service>
	handle_path /api/memory/* { reverse_proxy cerebro-memory-api:8000 }
	handle_path /api/docs/*   { reverse_proxy cerebro-docs-api:8000 }
	handle_path /api/flows/*  { reverse_proxy cerebro-flows-api:8000 }
	handle_path /api/planner/* { reverse_proxy cerebro-planner-api:8000 }   # no legacy alias
	handle_path /api/hooks/*   { reverse_proxy cerebro-hooks-api:8000 }     # no legacy alias
	handle_path /api/auth/*   { reverse_proxy cerebro-auth-api:8000 }

	@api_reference path /api /api/
	handle @api_reference { redir * /docs/api 302 }   # the API reference is in the docs site

	handle /mcp* { reverse_proxy cerebro-mcp:8000 { flush_interval -1 } }      # MCP over HTTP

	# legacy aliases (same backends, no /api): /memory /flows /auth, and /install/*
	@docs_api path /docs/health /docs/categories /docs/categories/* /docs/documents /docs/documents/* ...
	handle @docs_api { uri strip_prefix /docs; reverse_proxy cerebro-docs-api:8000 }   # docs API alias
	# everything else: the web portal
}
```

(Abbreviated: `gateway/Caddyfile` is the source of truth.) Public layout: the four
APIs live under **`/api/<service>`**; `/api` and `/api/` redirect to the API reference (`/docs/api`); `/mcp` is the MCP
server; the old `/<service>` prefixes remain **aliases** of the same backends so existing
deployments, scripts and saved CLI logins keep working; everything else is the portal.

**`/docs` is shared.** It is both the documentation site and the old alias of the docs API, so it is
not forwarded as a whole: the `@docs_api` matcher lists the API's top-level routes (`health`,
`stats`, `size`, `activity`, `categories*`, `documents*`, `openapi.json`), which reach
`cerebro-docs-api` with the prefix stripped, and every other path under `/docs` goes to the portal.
A new top-level route in `cerebro-docs` must be added to that matcher to be reachable through the
alias (`/api/docs/...` needs nothing), and no documentation section may take one of those names.

**The documentation site** (`packages/cerebro-portal`) is a second Vite entry (`docs.html`,
`src/docs/`) in the portal image; `nginx.conf` answers `/docs` and `/docs/*` with `docs.html`. It is
public; only its API section calls the APIs. Pages are Markdown files in `content/docs/<section>/<page>.md`, bundled at
build time; `src/docs/manifest.ts` sets the sections, their order and the grouping of pages, and
each page has the address `/docs/<section>/<page>`.

**The API reference** (`/docs/api`, `src/docs/api/`) is a section of that site: an overview page
(Markdown) and one page per endpoint, `/docs/api/<service>/<operation function>`, built in the browser
from each service's `/api/<service>/openapi.json`, so it shows what the running instance serves; a
service that does not answer only takes its own endpoints with it. The summaries, descriptions and
tags are written in the FastAPI routes and models (English). The Spanish edition is
`content/docs/es/api-reference.json`, keyed by service, `operationId` and `Model.field`;
`packages/cerebro-cli/tests/test_api_reference_translations.py` fails when an operation, parameter,
field or tag lacks either language. **Try it** sits in the shell's side panel: it sends same-origin
requests with a token the reader types, which is kept in memory only (never stored), asks before
deleting or cutting something off, and offers "Copy as cURL" with `$CEREBRO_TOKEN` in place of the token.

**Forwarded headers.** The gateway keeps an incoming `X-Forwarded-For` only from `CEREBRO_TRUSTED_PROXIES`
(none by default). The scheme is handled apart: a `map` passes `X-Forwarded-Proto: https` on to
`cerebro-auth` and `cerebro-mcp` whoever sends it, so discovery announces `https` behind a TLS proxy. Keep
the `Host` header in the outer proxy. **Portal headers.** `packages/cerebro-portal/nginx.conf` sends the
`Content-Security-Policy` (same origin only, no inline script: the theme is `public/theme.js`),
`nosniff`, `X-Frame-Options` and `Referrer-Policy` at server level. The APIs serve `openapi.json` but no
Swagger or ReDoc page.

**Pinned dependencies.** `scripts/lock_python.py` (needs `uv`) writes `requirements-dev.lock` (CI) and a
`requirements.lock` with hashes per image and for the CLI binary; rerun it after changing a
`pyproject.toml`. `tests/test_supply_chain.py` of `cerebro-cli` checks locks, pinned actions, install
scripts and documented install commands.

**`/mcp`** is the `cerebro-mcp` container (`python -m cerebro_mcp.http`, image built from the repo
root because it needs `cerebro-clients`): the same tools as the stdio server, over streamable HTTP,
**stateless**. Every request must carry `Authorization: Bearer <token>`; the server answers 401
itself when it is missing (see "OAuth for connectors" below) and otherwise forwards that token to the APIs on each call (a
`_ClientProxy` resolves the client for the request's token; the environment token is ignored in
this mode), so the caller can do exactly what their token allows. State that used to be per process
(the pending disambiguation of `memory_search`) is keyed by token. It talks to the APIs over the
compose network (`CEREBRO_*_URL=http://cerebro-<x>-api:8000`) and holds no secret.

**OAuth for connectors** (`cerebro-auth`, `oauth.py`, migration `004_oauth.sql`). A connector
(claude.ai, ChatGPT, Cursor, ...) cannot be given a header: adding it must open a sign-in page and
register the token afterwards. `cerebro-auth` is therefore also a small OAuth 2.1 authorization
server (authorization code + PKCE S256, public clients), reached through the gateway:

| Piece | Where |
|---|---|
| Challenge | `401` from `/mcp` with `WWW-Authenticate: Bearer resource_metadata=".../.well-known/oauth-protected-resource/mcp"` |
| Discovery (RFC 9728 / 8414) | `/.well-known/oauth-protected-resource[/mcp]` and `/.well-known/oauth-authorization-server` (Caddy `handle /.well-known/oauth-*` -> `cerebro-auth`) |
| Registration (RFC 7591) | `POST /api/auth/oauth/register`, open to any client (standard OAuth, so every MCP provider connects); redirect must be https, loopback http or an app scheme (`cursor://`); `javascript:`/`data:`/`file:`/plain http are refused, addresses with user information or a non-ASCII or encoded host are refused, and `OAUTH_REDIRECT_ALLOWLIST` can narrow it (matched by scheme, host, port and path segments, at registration and authorization). At most 10 addresses of 2,000 characters, 16 KB bodies, 30 registrations an hour per public address |
| Sign-in | `GET/POST /api/auth/oauth/authorize`: centred card in the portal's palette; a script reads the portal session from `localStorage` (same origin) and, when it is live, shows the user with **Confirm connection**, which posts that session token; otherwise username + password (same attempt limits as `/login/password`) |
| Tokens | `POST /api/auth/oauth/token` (form-encoded): `authorization_code` (60 s, single use, PKCE) and `refresh_token` (no expiry, rotated: using the old one again after 30 s closes the connection, migration `009`) |

The access token **is an ordinary session token** (`session:<user>:<hex>`, 12 h), so memory, docs,
flows and auth validate it with no change and revoking/disabling it works as for any session.
Codes and refresh tokens are stored hashed; a refresh re-checks that the user is still active (or
that the master is still configured), and refuses when the session token issued with it
(`oauth_refresh_tokens.session_token_hash`, migration `005`) was revoked or disabled. Registration is
bounded (unused clients purged after a day; past 1000 unused ones the oldest is dropped). "Confirm connection" accepts only live session tokens
opened in the portal (`api_tokens.origin = 'portal'`, migration `007`; the portal sends
`origin: "portal"` to `/login/password`, a `remember` login defaults to `cli` and connector tokens are
`mcp`), so no CLI, connector or service token can be turned into a new connection. `cerebro-mcp` additionally asks `POST /login` of
`cerebro-auth` (cached 30 s) whether the bearer is still valid, because an expired token must be an
HTTP `401` for the connector to use its refresh token; if the auth service is unreachable the
request goes on and the APIs decide. The external address in the metadata is `CEREBRO_PUBLIC_URL`
(passed to both services; `PUBLIC_URL` in `cerebro-auth`) or, when empty, the forwarded headers.
The routes are `include_in_schema=False`, so the API reference and Postman do not list them.


`handle_path` **strips the prefix** before forwarding: `/api/memory/contexts`
(or the alias `/memory/contexts`) reaches `cerebro-memory-api` as `/contexts`; the alias `/docs/categories` reaches
`cerebro-docs-api` as `/categories`; `/flows/flows/INC-1` reaches
`cerebro-flows-api` as `/flows/INC-1` — the repeated `flows` segment there is
that API's own top-level resource (`GET /flows/{code}`), not a routing
mistake.

**Why it exists**: without it, anyone deploying this ecosystem behind their
own reverse proxy (a VPS, someone else's Caddy/nginx) needs one
`reverse_proxy` block per internal service, and that number grows every time a
new module is added. With the gateway, one block
(`reverse_proxy 127.0.0.1:8080`) covers the whole ecosystem regardless of how
many services it has — `CEREBRO_MEMORY_URL=https://your-domain/api/memory` (same
pattern for `_DOCS_`/`_FLOWS_`) is then enough for `MemoryClient`/
`DocsClient`/`FlowsClient` to work with **zero code changes**, since they
already build final URLs by concatenating `base_url` + a relative path.

It does **not** replace each API's direct host port (those stay reachable for
local dev or direct access inside the compose network) — it's an additional,
optional layer. Any new module added to the ecosystem must add its own
`handle_path` block here, rather than forcing whoever deploys it to touch
their own external reverse proxy config (see §8).

---

### 6.1 Postman collection

`docs/postman/cerebro.postman_collection.json` is **generated, not written**: `scripts/generate_postman.py`
imports each service's `create_app()`, takes its OpenAPI document and emits a Postman v2.1
collection (folders per service, then per first path segment). Variables: `baseUrl` (the gateway) and
`token`; requests use `{{baseUrl}}/api/<service>/…`, path parameters as `:name`, optional query
parameters disabled, JSON bodies from the schema, and `Auth > Sign in with password` saves the session
token into `token`. Run it after any endpoint/contract change; CI runs it with `--check`.

## 7. Testing conventions

Every package with an integration suite (`cerebro-memory`, `cerebro-docs`,
`cerebro-flows`, `cerebro-planner`, `cerebro-hooks`, `cerebro-cli`, and transitively `cerebro-clients`) isolates
its tests against an **ephemeral** `cerebro_test` database, dropped and
recreated in a `pytest_configure` hook (`tests/conftest.py`) — deliberately
*not* a fixture, because `api.py` instantiates `app = create_app()` at module
level (needed for `uvicorn <pkg>.main:app` in production), which calls the
`@lru_cache`d `get_settings()` at *import* time, during pytest's collection
phase — before any fixture, no matter how early, gets to run. `pytest_configure`
runs before collection, in time to override `DATABASE_URL`/`REDIS_URL` before
any test module (and therefore `api.py`) is imported. Without a reachable
Postgres/Redis, the integration suites skip cleanly rather than failing.
`cerebro-flows`' variant additionally does `FLUSHDB` on a dedicated Redis
logical database (`/15`).

```bash
pip install -r requirements-dev.txt   # once, from the root: never one package alone
cd packages/<package>
pytest
```

The portal (`cerebro-portal`) has no database: its checks run in the `portal` job of
`.github/workflows/tests.yml`, parallel to the Python suites — and locally with
`pnpm install && pnpm typecheck && pnpm test && pnpm build` from `packages/cerebro-portal`
(`pnpm test` includes the en/es translation parity test). Every dependency comes from the npm registry or
from `vendor/`, so neither the job nor the portal's Dockerfile needs git.

The signed-in portal is Tabdeck UI's `AppShell` (`src/components/Shell.tsx`). The URL is the
source of truth for the active tab (`/` is Home); `src/lib/shell.ts` maps routes to panels as pure
functions and keeps what a URL cannot carry (open tabs, the last query string of each, the selected
category, sidebar sizes) in `localStorage` under `cerebro.shell.<user>`. Each panel has one card
without header holding its page, and a panel picked in the sidebar or the search is rewritten to
that card. Only the active tab's page is mounted, because pages read their state from the query
string (document tabs are the exception, below); the router runs with `useTransitions={false}` so tabs and URL change in the same render. A
new screen needs its path and panel in `lib/shell.ts`, and its entry in `PANEL_UI`. Routes of modules the session cannot see, and administration routes for
non-admins, redirect to `/`. The Home (`src/pages/Dashboard.tsx`) draws its charts with
`tabdeck-ui/charts`.

The Memory screens (`src/pages/Contexts.tsx` at `/contexts`, `src/pages/Records.tsx` at
`/memories`; Records keeps the panel id `memory`, which browsers have stored) run to the edges of the
view (`flush` in `PANEL_UI`) and are laid out by `src/components/SplitView.tsx`: the page and a side
panel that docks beside it, or covers it when there is no room. They use `tabdeck-ui/data` (cards,
table, view switch) and `src/screens.css`. Since only the active tab is mounted, unsaved form values
and which form was open are kept in memory by `src/lib/drafts.ts`, which also drives the discard,
reload and sign-out warnings. Context counts come from `GET /memory/stats`, so they follow the
caller's ownership. `localStorage` keeps `cerebro.memory.pageSize`, `cerebro.memory.contextsView` and
`cerebro.sidePanelWidth`, plus the column layout of each table (`cerebro.memory.contextsColumns`,
`cerebro.memory.recordsColumns`). Archiving a context has no API yet: its controls are disabled.

The Documents screens (`src/pages/Categories.tsx` at `/documents/categories`, `src/pages/Documents.tsx`
at `/documents`) are built the same way and share those parts (`listParts.tsx`, `parts.tsx`,
`SplitView`, `useColumnLayout`); `localStorage` keeps `cerebro.docs.categoriesView`,
`cerebro.docs.categoriesColumns` and `cerebro.docs.listColumns`. `?category=<slug>` filters the list.
A document is a Tabdeck *item tab* (`renderItem`, `src/components/DocumentTab.tsx`) at
`/documents?doc=<category>/<slug>`: its tab id is a stable key (`doc:d1`), and the address behind it
is kept in the shell state, so a rename or move updates the same tab. Item tabs stay mounted once
visited, so their editor state and scroll survive switching. The shell state is controlled by the
portal, which is how closing a tab with unsaved changes asks first. Headings, anchors and the table
of contents come from `src/lib/outline.ts`. Its side bar takes its width, resize handle and narrow
layout from `useSidePanel` (`SplitView.tsx`), the same as the docked panels. Archiving a category has no API yet.

The Flows screens are `src/pages/FlowCategories.tsx` (`/workflows/categories`), `src/pages/Flows.tsx`
(`/workflows`; its panel id stays `workflows`, which browsers have stored) and `src/pages/Runs.tsx`
(`/workflows/runs`; `?run=<id>` opens the side panel, `?flow=<code>` narrows the list). A flow is an item
tab (`src/components/FlowTab.tsx`) at `/workflows?flow=<code>`, sharing the tab ids, the unsaved-changes
guard and `useSidePanel` with documents. The old `/workflows?tab=runs` redirects to `/workflows/runs`
(`redirectFor` in `lib/shell.ts`, which also converts a saved shell state). `localStorage` keeps
`cerebro.flows.categoriesView`, `cerebro.flows.categoriesColumns`, `cerebro.flows.listColumns`,
`cerebro.flows.pageSize`, `cerebro.runs.listColumns` and `cerebro.runs.pageSize`. Archiving a flow
category has no API yet.

The Administration screens are `src/pages/Users.tsx` (`/admin`, `?user=<name>`), `src/pages/Groups.tsx`
(`/admin/groups`, `?group=<slug>`), `src/pages/ApiTokens.tsx` (`/admin/tokens`, `?token=<id>`),
`src/pages/Logs.tsx` and `src/pages/Backup.tsx`, with the same `SplitView` and table parts;
`src/components/useListPanel.tsx` holds the selection in the URL and the unsaved-changes guard, and
`src/lib/adminForms.ts` the form and filter logic. The old `/admin?tab=groups` and `/admin?group=<slug>`
redirect to `/admin/groups` (`redirectFor`). Passwords and new token secrets live only in component
state, never in drafts or storage; `holdUnsaved` (`lib/drafts.ts`) still makes leaving ask first.
`localStorage` keeps `cerebro.admin.groupsView` and the column layout of the three tables.

Theme and language preferences have one owner, `src/lib/preferences.ts`: `localStorage`
`cerebro.themePreference` (`light`, `dark`, `system`) and `cerebro.langPreference` (`en`, `es`,
`system`), where a missing value means `system`. The older `cerebro.theme` and `cerebro.lang` held
auto-detected values, so they are removed on load and never read. It toggles the `dark` class, follows `prefers-color-scheme`, the
browser language and other tabs, and i18next takes its language from it; `TabdeckProvider` takes
the painted theme (`subscribePaint`, so the shell changes inside the cross-fade) and that language. The inline script in
`index.html` applies the theme before the bundle loads; `preferences.test.ts` keeps both rules equal.
Later theme changes cross-fade with a view transition, or with the `.theme-fade` transitions of
`index.css` where the browser lacks it, and swap at once under `prefers-reduced-motion`.

The sign-in screen is drawn at 1600x900. When the window allows a scale of at least 0.8
(`src/lib/canvas.ts`) the whole canvas is zoomed to fit and centred; otherwise the fluid layout
applies. Inside the canvas avoid viewport units, and use the `short:` variant (excluded there) for
short-window spacing.

The version shown on the sign-in screen is `version` in the portal's `package.json`, injected by
Vite (its Docker build context is only that folder); `version.test.ts` fails when it differs from the
newest release heading in `CHANGELOG.md`. The portal's fonts (IBM Plex) come from the
`@fontsource` packages, so they are part of the build.

The colors, radii and base rules of both pages are the portal's own, in `src/index.css`: CSS variables
per theme (`:root` and `.dark`) exposed as Tailwind utilities. Confirmations are Tabdeck UI's
`ConfirmDialog`, wrapped by `Confirm` (`src/components/parts.tsx`) and restyled in `src/screens.css`.

Tabdeck UI (the React library of the portal's shell and of all its screens) is not
published to npm, so its built package is committed as
`packages/cerebro-portal/vendor/tabdeck-ui-<version>.tgz` and referenced with a `file:`
dependency; the Dockerfile copies `vendor/` before installing. To update it, replace the tarball
(built without source maps) and run `pnpm add ./vendor/tabdeck-ui-<version>.tgz`, which records the new checksum in the
lockfile (required even when the version number does not change). Once the library is on npm,
the dependency becomes a normal version range and `vendor/` goes away.

This mechanism, and the CLI/branching/merge-approval workflow rules around it,
are documented in full in `CLAUDE.md` — this manual doesn't duplicate that
content.

---

## 8. Extending the ecosystem: adding a module

Following the four-layer pattern (§1.3), adding a new service — call it
`cerebro-widgets` — looks like:

1. **Scaffold the package**: `packages/cerebro-widgets/` mirroring an existing
   service's layout (`pyproject.toml`, `src/cerebro_widgets/`, `db/migrations/`,
   `tests/`, `Dockerfile`). Give it its own Postgres schema
   (`cerebro_widgets`) — never reuse or cross-reference another service's
   schema.
2. **Migration layer**: `db/migrations/001_init.sql`, following the same
   "unqualified objects land in the right schema because `search_path` is
   already set by `db.py`'s pool creation" pattern as the existing services.
   Include your own `api_tokens` table if this service needs its own
   auth-scoped tokens (until §4.2's unification lands, this is still the
   expected pattern — duplicate `auth.py`, don't share it).
3. **`config.py`**: a `pydantic-settings` `Settings` class mirroring
   `cerebro_docs.config`/`cerebro_flows.config` — `database_url`, `api_token`,
   `app_host`/`app_port`, `migrations_dir`, plus whatever this service
   uniquely needs. Never hardcode a URL/port/token.
4. **`api.py`**: a FastAPI app via `create_app(settings)`, with `/health`
   requiring no auth, every other route behind `require_scope(...)`, and
   scope-appropriate `allowed_*` enforcement if the service has a
   category/context-like isolation concept. **Do not** add `from __future__
   import annotations` if you declare nested `Depends(...)` inside
   `create_app()` (§1.3).
5. **`cerebro-clients`**: add `widgets_client.py` (`WidgetsClient(BaseClient)`)
   with one method per endpoint, plus the corresponding `widgets_base_url()`/
   `widgets_token()` entries in `config.py` (`CEREBRO_WIDGETS_URL`, sharing the
   same `CEREBRO_TOKEN`/`CEREBRO_AGENT_NAME` as the others unless there's a
   specific reason not to).
6. **`cerebro-mcp`**: instantiate `_widgets = WidgetsClient()` in `server.py`
   and add `@_tool`-decorated `widget_*`-prefixed functions, each calling
   a client method and returning `{"error": "..."}` on any
   `CerebroAPIError`/`CerebroConnectionError` — never let an exception
   propagate to the model. Update the `FastMCP(instructions=...)` string if
   the new tool family changes how a model should decide what to use when.
7. **`cerebro-cli`**: add `widget_commands.py` with an `argparse` subtree
   under a new `widget` subcommand, wired into `main.py`, following the same
   client-call-then-print pattern as `docs_commands.py`/`flow_commands.py`.
8. **`compose.yaml`**: add a `cerebro-widgets-api` service under the `full`
   profile, same shape as the existing three (`depends_on: postgres:
   service_healthy` [+ any other infra it needs], `env_file: .env`,
   `DATABASE_URL` override for the in-network Postgres hostname, a
   `CEREBRO_WIDGETS_HOST_PORT`-configurable port mapping, and a `/health`
   healthcheck).
9. **`gateway/Caddyfile`**: add a `handle_path /widgets/* { reverse_proxy
   cerebro-widgets-api:8000 }` block — this is mandatory for any new module,
   so whoever deploys the ecosystem behind their own reverse proxy never has
   to add a new block on their end (§6).
10. **Tests**: a `tests/conftest.py` with the same `pytest_configure`
    ephemeral-database pattern as the existing services (§7); unit tests for
    anything with pure logic (validators, parsers), integration tests for the
    API behind a real Postgres.
11. **Docs**: add the new package to this manual's per-package section and API
    reference tables, and to `CLAUDE.md`'s module table — keep both in sync
    with what's actually implemented, the same standard this manual was held
    to.

If the new module's auth needs turn out to require cross-service knowledge
(e.g. "can this token see widgets *and* docs"), that's exactly the gap §4.2's
planned `cerebro_auth` unification is meant to close — don't build a one-off
bridge for it in the meantime without checking the living design doc first.

## Calendar synchronization

`cerebro-calendar` keeps two-way copies of events from Google, Microsoft and CalDAV. `engine.py` does the exchange
(pull, then push) under a per-calendar lease; `remote/` holds one client per provider; `oauth.py` the PKCE sign-in,
token refresh and the Microsoft certificate assertion; `connections.py` the endpoints. Deletions are sent only from
the `deletions` table, written by an explicit delete, and rows are removed locally only after a complete listing.
Credentials are encrypted with `CALENDAR_SECRET_KEY`; CalDAV addresses go through the importer's SSRF guard
(`fetcher.py`). Providers are faked in `tests/fakes.py`: no test reaches them.
