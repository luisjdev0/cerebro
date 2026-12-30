# The internal gateway

A Caddy service that puts every part behind one port, so that the proxy of your server needs a single rule. Its configuration is `gateway/Caddyfile`.

## Routes

```diagram
One port :: Gateway
↓ by path
To :: /api/...; the four APIs | /mcp; MCP server | /install; scripts | the rest; portal and docs
```

| Path | Goes to |
|---|---|
| `/api/memory/`, `/api/docs/`, `/api/flows/`, `/api/auth/` | Each API, with the prefix removed |
| `/api` and `/api/` | A redirect to the [API reference](/docs/api/overview) |
| `/mcp` | The MCP server |
| `/.well-known/oauth-*` | Discovery for connectors, answered by `cerebro-auth` |
| `/install/` | The install scripts of the command line |
| `/health` | The health of the gateway |
| `/docs` | This documentation |
| Anything else | The web portal |

## Older addresses

`/memory/`, `/docs/`, `/flows/` and `/auth/` still reach the APIs, so that old scripts keep working. Use `/api/<service>` in new ones.

`/docs` is shared: only the routes of the documents API (health, stats, size, activity, categories, documents and `openapi.json`) go to that API, and the rest is this documentation.

## Adding a service

A new module adds its own route here, so that whoever deploys cerebro never has to change their proxy.
