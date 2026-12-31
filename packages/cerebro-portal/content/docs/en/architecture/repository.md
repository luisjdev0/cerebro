# Repository layout {#repository-layout}

One repository holds every part. Each folder under `packages/` is an independent package with its own dependencies, tests and, for the services, `Dockerfile` and migrations.

## Top level {#folders}

| Path | What is in it |
|---|---|
| `packages/` | The ten packages |
| `gateway/Caddyfile` | The routing table of the single entry point |
| `gateway/install/` | Install scripts of the command line, served at `/install/` |
| `compose.yaml`, `.env.example` | The whole stack and every setting |
| `skills/cerebro/` | The skill that teaches a model to use the MCP tools |
| `scripts/` | `generate_postman.py`, `lock_python.py`, `seed_demo.py`, `measure_responses.py` |
| `requirements-dev.txt`, `requirements-dev.lock` | Every package for local development, and the pinned dependencies of CI |
| `docs/` | Manuals and the Postman collection |
| `.github/workflows/` | `tests.yml` and `release-cli.yml` |

## Packages and dependencies {#packages}

```mermaid
flowchart LR
    cli["cerebro-cli"] --> clients["cerebro-clients: HTTP SDK"]
    mcp["cerebro-mcp"] --> clients
    cli -.->|"Markdown importer"| memory
    clients --> memory["cerebro-memory"]
    clients --> docs["cerebro-docs"]
    clients --> flows["cerebro-flows"]
    clients --> planner["cerebro-planner"]
    clients --> hooks["cerebro-hooks"]
    clients --> calendar["cerebro-calendar"]
    clients --> auth["cerebro-auth"]
    portal["cerebro-portal: TypeScript"] --> memory & docs & flows & planner & auth
```

## Where things are in a service {#service-files}

The six services share the same shape, under `packages/<package>/src/<module>/`.

| File | Contents |
|---|---|
| `main.py` | Starts uvicorn |
| `api.py` | `create_app()`: request and response models, every route and its rules |
| `auth.py` | `get_principal`, `require_scope`, `require_admin` and the `Principal` class |
| `config.py` | `Settings`, read from the environment |
| `db.py` | `create_pool` and `apply_migrations` (flows also `create_redis`) |
| `../../db/migrations/` | Numbered SQL files |

Module logic lives beside them:

| Package | Files |
|---|---|
| `cerebro-memory` | `retrieval.py` (hybrid search), `context_engine.py`, `graph.py`, `embeddings.py`, `security.py`, `markdown_importer.py` |
| `cerebro-docs` | `sections.py` (edit by heading), `slugs.py` |
| `cerebro-flows` | `engine.py`, `schema.py` (YAML model), `diagram.py` |
| `cerebro-planner` | Its rules are all in `api.py` |
| `cerebro-hooks` | `scheduler.py`, `cron.py`, `execute.py`, `secretbox.py`; the runner is `runner/runner.py` |
| `cerebro-calendar` | `items.py`, `recurrence.py`, `fetcher.py`, `ics.py`, `sync.py` |
| `cerebro-auth` | `passwords.py`, `oauth.py`, `account.py` |

## What each package may do {#boundaries}

| Package | Does | Does not |
|---|---|---|
| `cerebro-memory` | Memories, contexts, edges, search. Owns `cerebro_memory` | Write to other schemas |
| `cerebro-docs` | Documents, categories, versions, redirects. Owns `cerebro_docs` | Write to other schemas |
| `cerebro-flows` | Validates and runs flows. Owns `cerebro_flows` and the run pointers | Run the tools a step mentions: the caller does that |
| `cerebro-planner` | Projects, stages and tasks. Owns `cerebro_planner` | Read other modules: it keeps their slugs as text |
| `cerebro-hooks` | Scheduled webhooks and commands. Owns `cerebro_hooks` | Run a command itself: the runner does |
| `cerebro-calendar` | Calendars, events, imports and `.ics` links. Owns `cerebro_calendar` | Read other modules' tables: it calls the functions they publish |
| `cerebro-auth` | Users, groups, tokens, sign-in, OAuth, backup. Owns `cerebro_auth` | Sit in the path of other requests |
| `cerebro-clients` | One method per endpoint and error reporting | Validate or decide anything |
| `cerebro-mcp` | Maps tool calls to client calls and trims the answers for a model | Hold business logic or handle passwords |
| `cerebro-cli` | Commands and interactive menus | Hold business logic |
| `cerebro-portal` | The web portal and this site | Touch the database |

The services do not import each other. A few small things, such as reading Markdown headings, are repeated on purpose instead of creating a shared library.
