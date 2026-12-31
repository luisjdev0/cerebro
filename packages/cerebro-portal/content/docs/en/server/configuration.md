# Configuration

Everything is set with environment variables in `.env`, next to `compose.yaml`. `.env.example` explains them. After changing one, run `docker compose --profile full up -d`.

## Secrets and access

| Variable | Meaning | Default |
|---|---|---|
| `API_TOKEN` | Root token: full access. Required, at least 16 characters | none: the services do not start without it |
| `POSTGRES_PASSWORD` | Password of the database | required |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Master user, password of 10 characters or more | empty, disabled |
| `CEREBRO_PUBLIC_URL` | Public address, without a final slash | taken from the request |
| `OAUTH_REDIRECT_ALLOWLIST` | Addresses of the providers allowed to connect (scheme, host and path), separated by commas | any |
| `CEREBRO_TRUSTED_PROXIES` | Proxies whose forwarded client address the gateway keeps, such as `private_ranges` | none |

## Ports

| Variable | Default |
|---|---|
| `CEREBRO_GATEWAY_HOST_PORT` | 8080 |
| `CEREBRO_GATEWAY_BIND` | 127.0.0.1 |
| `POSTGRES_HOST_PORT` | 5432 |
| `REDIS_HOST_PORT` | 6379 |
| `CEREBRO_MEMORY_HOST_PORT` | 8005 |
| `CEREBRO_DOCS_HOST_PORT` | 8006 |
| `CEREBRO_FLOWS_HOST_PORT` | 8007 |
| `CEREBRO_AUTH_HOST_PORT` | 8008 |
| `CEREBRO_PLANNER_HOST_PORT` | 8009 |

Only the gateway is meant to be reached from outside.

## Sessions and runs

| Variable | Meaning | Default |
|---|---|---|
| `SESSION_TTL_HOURS` | Length of a portal session | 12 |
| `MAX_FAILED_ATTEMPTS` | Wrong passwords for an account from one address before refusing | 5 |
| `MAX_FAILED_ATTEMPTS_PER_ACCOUNT`, `MAX_FAILED_ATTEMPTS_PER_ADDRESS` | The same per account from anywhere, and per public address | 20 and 30 |
| `LOCKOUT_MINUTES` | How long the refusal lasts | 15 |
| `FLOW_RUN_TTL_HOURS` | Idle time before a run expires | 72 |

## Embeddings

| Variable | Default |
|---|---|
| `EMBEDDING_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| `EMBEDDING_DIMENSION` | 384 |

> Choose the model before saving memories. The dimension is fixed in the database, so changing it later means recomputing every memory. The model is included when the image is built.

## Context engine

These tune how a search without a context [chooses one](/docs/concepts/contexts#searching-without-naming-a-context). The defaults are calibrated; change them only to experiment.

| Variable | Default |
|---|---|
| `CONTEXT_ENGINE_CANDIDATE_POOL` | 20 |
| `CONTEXT_ENGINE_DOMINANCE_THRESHOLD` | 0.45 |
| `CONTEXT_ENGINE_MARGIN_THRESHOLD` | 0.25 |
| `CONTEXT_ENGINE_PREFERENCE_BOOST_PER_WEIGHT` | 0.008 |
| `CONTEXT_ENGINE_MENTION_BOOST` | 0.12 |
| `CONTEXT_ENGINE_CANDIDATES_MIN`, `CONTEXT_ENGINE_CANDIDATES_MAX` | 2 and 4 |
| `CONTEXT_ENGINE_RESULTS_PER_CANDIDATE` | 3 |

`CONTEXT_ENGINE_RESOLVER=ollama`, with `OLLAMA_URL` and `OLLAMA_MODEL`, adds an optional local model to decide ambiguous cases. It is off (`none`) by default.

## Connections

`DATABASE_URL`, `REDIS_URL`, `APP_HOST` and `APP_PORT` matter only when you run a service outside Docker. Compose sets them inside its network.
