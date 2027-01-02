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
| `CEREBRO_HOOKS_HOST_PORT` | 8011 |

Only the gateway is meant to be reached from outside.

## Sessions and runs

| Variable | Meaning | Default |
|---|---|---|
| `SESSION_TTL_HOURS` | Length of a portal session | 12 |
| `MAX_FAILED_ATTEMPTS` | Wrong passwords for an account from one address before refusing | 5 |
| `MAX_FAILED_ATTEMPTS_PER_ACCOUNT`, `MAX_FAILED_ATTEMPTS_PER_ADDRESS` | The same per account from anywhere, and per public address | 20 and 30 |
| `LOCKOUT_MINUTES` | How long the refusal lasts | 15 |
| `FLOW_RUN_TTL_HOURS` | Idle time before a run expires | 72 |

## Hooks

[Hooks](/docs/concepts/hooks) need nothing to call webhooks. Secret headers and commands need a secret each.

| Variable | Meaning | Default |
|---|---|---|
| `HOOKS_SECRET_KEY` | Encrypts the secret headers. At least 32 random characters | empty: secret headers are refused |
| `HOOKS_RUNNER_SECRET` | Shared by the API and the command runner. At least 32 random characters | empty: the runner does not start |
| `HOOKS_RUNNER_MEMORY`, `HOOKS_RUNNER_CPUS` | Limits of the runner | `512m` and 1 |
| `HOOKS_RUNNER_NO_NEW_PRIVILEGES` | Set to `false` only if the runner fails to start with "operation not permitted", as happens with Docker installed as a snap | `true` |
| `HOOKS_MAX_CONCURRENT` | Runs at the same time, per API process | 10 |
| `HOOKS_KEEP_RUNS` | Runs kept of each hook | 50 |

Generate each secret with `openssl rand -hex 32`. Keep `HOOKS_SECRET_KEY` somewhere safe: a backup of the database does not include it, and without it the stored secrets cannot be read.

The command runner is off by default. To turn it on, set `HOOKS_RUNNER_SECRET` and add its profile:

```bash
docker compose --profile full --profile hooks-runner up -d
```

Use the same two profiles when you update, or the runner keeps the old image. It runs on a network of its own, with the API as its only neighbour, and can reach the internet and your local network.

## Calendar {#calendar}

Own events in the [calendar](/docs/concepts/calendar) need nothing. Importing calendars, subscription links and [connected calendars](/docs/server/calendar-sync) need a key.

| Variable | Meaning | Default |
|---|---|---|
| `CALENDAR_SECRET_KEY` | Encrypts imported addresses, links and the credentials of connected calendars. At least 32 random characters | empty: no imports, links or connections |
| `CEREBRO_PUBLIC_URL` | The whole link is built on it, and with `https` providers return to it | empty: only the path is shown; connecting asks to paste an address |
| `CALENDAR_ALLOW_PRIVATE_URLS` | Lets calendars be imported, and CalDAV servers reached, on private networks | `false` |
| `CALENDAR_MAX_BYTES`, `CALENDAR_MAX_EVENTS` | Limits of an imported file | 5000000 and 5000 |
| `CALENDAR_SYNC_MAX_EVENTS` | Events read from one connected calendar | 20000 |

Generate the key with `openssl rand -hex 32` and keep a copy: a backup of the database does not include it.

> With `CALENDAR_ALLOW_PRIVATE_URLS=true`, anyone who can import a calendar or connect a CalDAV account can make the server request addresses of your network. Link-local addresses are always refused.

If you put another proxy in front, note that the secret of a link is in the path: do not log it.

## Legal pages of your instance {#legal}

Write `about.md` and `privacy.md` in the `legal/` folder of the deployment (or the folder `CEREBRO_LEGAL_DIR` points to) and this site shows them, without sign-in, at `/docs/legal/about` and `/docs/legal/privacy`. `about.es.md` and `privacy.es.md` add the Spanish text. A page without its file does not exist, and edits show on the next load. The server sends their text in the HTML, so they can be read without JavaScript. `legal/` has templates to start from. Google asks for both addresses to publish an OAuth app.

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
