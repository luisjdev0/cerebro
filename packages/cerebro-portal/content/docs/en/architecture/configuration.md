# Configuration {#configuration}

Settings come from the environment, usually a `.env` next to `compose.yaml` (start from `.env.example`). Each service reads them with a `Settings` class (`config.py`, pydantic-settings) that also reads a local `.env` and ignores unknown names. What to set when installing is in [server configuration](/docs/server/configuration); this page says where each value is used.

## Shared {#shared}

| Variable | Default | Used by |
|---|---|---|
| `DATABASE_URL` | A local PostgreSQL | The APIs |
| `API_TOKEN` | None: required, at least 16 characters | The APIs, as the root token |
| `APP_HOST`, `APP_PORT` | `0.0.0.0` and 8000 (docs 8010, flows 8020, planner 8040, hooks 8050, calendar 8070 outside Docker) | The APIs |

## Per service {#per-service}

| Variable | Default | Service |
|---|---|---|
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION` | The multilingual MiniLM, 384 | memory, also build arguments of its image |
| `CONTEXT_ENGINE_*` | See [retrieval](/docs/architecture/memory-retrieval#context-engine) | memory |
| `OLLAMA_URL`, `OLLAMA_MODEL` | Local Ollama | memory, with `CONTEXT_ENGINE_RESOLVER=ollama` |
| `REDIS_URL` | A local Redis | flows |
| `FLOW_RUN_TTL_HOURS` | 72 | flows |
| `HOOKS_SECRET_KEY`, `HOOKS_RUNNER_SECRET` | Empty: no secret headers, no commands | hooks (the runner gets only the second) |
| `HOOKS_RUNNER_URL`, `HOOKS_MAX_CONCURRENT`, `HOOKS_KEEP_RUNS`, `HOOKS_SCHEDULER` | Set by compose, 10, 50, `true` | hooks |
| `CALENDAR_SECRET_KEY`, `CALENDAR_ALLOW_PRIVATE_URLS`, `CALENDAR_MAX_BYTES`, `CALENDAR_MAX_EVENTS`, `CALENDAR_SYNC_MAX_EVENTS` | Empty, `false`, 5000000, 5000, 20000 | calendar |
| `CALENDAR_SCHEDULER`, `CALENDAR_TICK_SECONDS`, `CALENDAR_FETCH_TIMEOUT`, `CALENDAR_MANUAL_SYNC_SECONDS` | `true`, 30, 30, 30 | calendar |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Empty: no master user | auth |
| `SESSION_TTL_HOURS` | 12 | auth |
| `MAX_FAILED_ATTEMPTS`, `LOCKOUT_MINUTES` | 5 and 15 | auth |
| `PUBLIC_URL` (`CEREBRO_PUBLIC_URL` in compose) | Taken from the request | auth and MCP |
| `OAUTH_REDIRECT_ALLOWLIST` | Empty | auth |

## Stack only {#compose}

`POSTGRES_PASSWORD`, the `*_HOST_PORT` variables and `CEREBRO_GATEWAY_BIND` configure `compose.yaml`. The API ports are published on localhost.

## Clients {#clients}

`CEREBRO_MEMORY_URL`, `CEREBRO_DOCS_URL`, `CEREBRO_FLOWS_URL`, `CEREBRO_PLANNER_URL`, `CEREBRO_HOOKS_URL`, `CEREBRO_AUTH_URL`, `CEREBRO_GATEWAY_URL` (proposed at sign-in), `CEREBRO_TOKEN`, `CEREBRO_AGENT_NAME`, `CEREBRO_NO_INTERACTIVE`, and `MCP_HOST`, `MCP_PORT` for the HTTP server. See [clients](/docs/architecture/clients#configuration).

## Data that persists {#volumes}

```mermaid
flowchart LR
    pg["postgres"] --> v1[("knowledgeos-pgdata")]
    redis["redis: append only file, every second"] --> v2[("cerebro-redis-data")]
```

The database, its user and its volume keep the older name `knowledgeos`.
