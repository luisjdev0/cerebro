# Configuración {#configuration}

Los ajustes vienen del entorno, normalmente un `.env` junto a `compose.yaml` (parte de `.env.example`). Cada servicio los lee con una clase `Settings` (`config.py`, pydantic-settings) que también lee un `.env` local e ignora nombres desconocidos. Qué definir al instalar está en [configuración del servidor](/docs/server/configuration); esta página dice dónde se usa cada valor.

## Comunes {#shared}

| Variable | Por defecto | Quién la usa |
|---|---|---|
| `DATABASE_URL` | Un PostgreSQL local | Las API |
| `API_TOKEN` | Ninguno: obligatorio, mínimo 16 caracteres | Las API, como token raíz |
| `APP_HOST`, `APP_PORT` | `0.0.0.0` y 8000 (docs 8010, flows 8020, planner 8040, programaciones 8050, calendario 8070 fuera de Docker) | Las API |

## Por servicio {#per-service}

| Variable | Por defecto | Servicio |
|---|---|---|
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION` | El MiniLM multilingüe, 384 | memory, además argumentos de compilación de su imagen |
| `CONTEXT_ENGINE_*` | Mira [recuperación](/docs/architecture/memory-retrieval#context-engine) | memory |
| `OLLAMA_URL`, `OLLAMA_MODEL` | Ollama local | memory, con `CONTEXT_ENGINE_RESOLVER=ollama` |
| `REDIS_URL` | Un Redis local | flows |
| `FLOW_RUN_TTL_HOURS` | 72 | flows |
| `HOOKS_SECRET_KEY`, `HOOKS_RUNNER_SECRET` | Vacías: sin cabeceras secretas ni comandos | programaciones (el ejecutor solo recibe la segunda) |
| `HOOKS_RUNNER_URL`, `HOOKS_MAX_CONCURRENT`, `HOOKS_KEEP_RUNS`, `HOOKS_SCHEDULER` | La define compose, 10, 50, `true` | programaciones |
| `CALENDAR_SECRET_KEY`, `CALENDAR_ALLOW_PRIVATE_URLS`, `CALENDAR_MAX_BYTES`, `CALENDAR_MAX_EVENTS`, `CALENDAR_SYNC_MAX_EVENTS` | Vacío, `false`, 5000000, 5000, 20000 | calendario |
| `CALENDAR_SCHEDULER`, `CALENDAR_TICK_SECONDS`, `CALENDAR_FETCH_TIMEOUT`, `CALENDAR_MANUAL_SYNC_SECONDS` | `true`, 30, 30, 30 | calendario |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Vacío: sin usuario maestro | auth |
| `SESSION_TTL_HOURS` | 12 | auth |
| `MAX_FAILED_ATTEMPTS`, `LOCKOUT_MINUTES` | 5 y 15 | auth |
| `PUBLIC_URL` (`CEREBRO_PUBLIC_URL` en compose) | Se toma de la petición | auth y MCP |
| `OAUTH_REDIRECT_ALLOWLIST` | Vacío | auth |

## Solo del sistema {#compose}

`POSTGRES_PASSWORD`, las variables `*_HOST_PORT` y `CEREBRO_GATEWAY_BIND` configuran `compose.yaml`. Los puertos de las API se publican en localhost.

## Clientes {#clients}

`CEREBRO_MEMORY_URL`, `CEREBRO_DOCS_URL`, `CEREBRO_FLOWS_URL`, `CEREBRO_PLANNER_URL`, `CEREBRO_HOOKS_URL`, `CEREBRO_AUTH_URL`, `CEREBRO_GATEWAY_URL` (se propone al iniciar sesión), `CEREBRO_TOKEN`, `CEREBRO_AGENT_NAME`, `CEREBRO_NO_INTERACTIVE`, y `MCP_HOST`, `MCP_PORT` para el servidor HTTP. Mira [clientes](/docs/architecture/clients#configuration).

## Datos que persisten {#volumes}

```mermaid
flowchart LR
    pg["postgres"] --> v1[("knowledgeos-pgdata")]
    redis["redis: archivo de solo anexar, cada segundo"] --> v2[("cerebro-redis-data")]
```

La base de datos, su usuario y su volumen conservan el nombre antiguo `knowledgeos`.
