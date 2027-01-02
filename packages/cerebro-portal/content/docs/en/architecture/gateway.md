# Gateway {#gateway}

The `gateway` service is a Caddy (`gateway/Caddyfile`) and the only port meant to be reachable. It listens on port 80 inside the network; `compose.yaml` publishes it on `CEREBRO_GATEWAY_BIND` (localhost by default) and `CEREBRO_GATEWAY_HOST_PORT` (8080). TLS is the job of your own proxy in front: see [HTTPS](/docs/server/https).

## Routing table {#routes}

| Path | Goes to | Note |
|---|---|---|
| `/health` | The gateway itself | Plain text |
| `/api/memory/*`, `/api/docs/*`, `/api/flows/*`, `/api/planner/*`, `/api/hooks/*`, `/api/calendar/*`, `/api/auth/*` | The seven APIs on port 8000 | The prefix is removed |
| `/api`, `/api/` | Redirect to `/docs/api` | Temporary, 302 |
| `/.well-known/oauth-*` | `cerebro-auth` | OAuth discovery |
| `/mcp*` | `cerebro-mcp` | Not stripped, flushed immediately |
| `/dav`, `/dav/*` | `cerebro-calendar` | CalDAV for [devices](/docs/server/calendar-sync#devices). Not stripped, 2 MB at most |
| `/.well-known/caldav` | Redirects to `/dav/` | Permanent, 301 |
| `/memory/*`, `/flows/*`, `/auth/*` | The same APIs | Older aliases. The planner and hooks have none |
| `/docs/legal/about`, `/docs/legal/privacy` | The site's page with the instance's own text written into it | Only while `legal/<name>.md` exists |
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

- Request bodies are limited: 64 KB for `cerebro-auth` (`/api/auth`, `/auth`, OAuth discovery), 16 MB for everything else (`413`).
- An incoming `X-Forwarded-For` is kept only from `CEREBRO_TRUSTED_PROXIES` (none by default).
- `/docs` is both the documentation site and the old alias of the documents API. A new top-level route of `cerebro-docs` must be added to `@docs_api` to be reachable without `/api`, and no section of the site may take one of those names.
- A new module needs its own `handle_path /api/<module>/*`, so that whoever deploys does not have to change their own proxy.

## Behind your own proxy {#forwarded}

The gateway passes `X-Forwarded-Proto: https` on, so OAuth discovery announces `https` behind a TLS proxy that keeps the `Host` header. The client address is different: it is kept only from [`CEREBRO_TRUSTED_PROXIES`](/docs/server/https#client-addresses).

Portal routes must not start with a prefix the gateway sends to an API.
