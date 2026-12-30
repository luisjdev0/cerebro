# Gateway {#gateway}

The `gateway` service is a Caddy (`gateway/Caddyfile`) and the only port meant to be reachable. It listens on port 80 inside the network; `compose.yaml` publishes it on `CEREBRO_GATEWAY_BIND` (localhost by default) and `CEREBRO_GATEWAY_HOST_PORT` (8080). TLS is the job of your own proxy in front: see [HTTPS](/docs/server/https).

## Routing table {#routes}

| Path | Goes to | Note |
|---|---|---|
| `/health` | The gateway itself | Plain text |
| `/api/memory/*`, `/api/docs/*`, `/api/flows/*`, `/api/auth/*` | The four APIs on port 8000 | The prefix is removed |
| `/api`, `/api/` | Redirect to `/docs/api` | Temporary, 302 |
| `/.well-known/oauth-*` | `cerebro-auth` | OAuth discovery |
| `/mcp*` | `cerebro-mcp` | Not stripped, flushed immediately |
| `/memory/*`, `/flows/*`, `/auth/*` | The same APIs | Older aliases |
| A list of paths under `/docs` | `cerebro-docs` | Older alias, `@docs_api` |
| `/install/*` | Files of `gateway/install` | Installers of the command line |
| Everything else | `cerebro-portal` | Portal and documentation |

## How a path is chosen {#order}

```mermaid
flowchart TD
    r["Request"] --> api{"/api/SERVICE?"}
    api -->|"yes"| svc["That API"]
    api -->|"no"| mcp{"/mcp or OAuth discovery?"}
    mcp -->|"yes"| m["cerebro-mcp or cerebro-auth"]
    mcp -->|"no"| legacy{"Legacy alias?"}
    legacy -->|"yes"| svc
    legacy -->|"no"| portal["cerebro-portal"]
```

## Two things to keep in mind {#caveats}

- `/docs` is both the documentation site and the old alias of the documents API. A new top-level route of `cerebro-docs` must be added to `@docs_api` to be reachable without `/api`, and no section of the site may take one of those names.
- A new module needs its own `handle_path /api/<module>/*`, so that whoever deploys does not have to change their own proxy.

## Behind your own proxy {#forwarded}

The `servers` block of the Caddyfile trusts the forwarded headers (`X-Forwarded-Proto`, `Host`) of a proxy that connects from a private or loopback address, such as one on the same server. That is how the OAuth discovery announces `https`. A proxy that connects from a public address is not trusted: set `CEREBRO_PUBLIC_URL`.

Portal routes must not start with a prefix the gateway sends to an API.
