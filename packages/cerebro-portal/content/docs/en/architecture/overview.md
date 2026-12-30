# Architecture

How cerebro is put together, for whoever wants to understand it, host it, fork it or contribute to it. The code is [on GitHub](https://github.com/luisjdev0/cerebro) under the MIT license.

## The whole system

```diagram
Clients :: Web portal; in the browser | Command line; cerebro | MCP connectors; no local install | Agents; local MCP server
↓ one HTTPS address
Gateway :: Caddy; routes by path
↓
Front ends :: Web portal and docs; static files | MCP server; /mcp
↓
Services :: cerebro-memory; FastAPI | cerebro-docs; FastAPI | cerebro-flows; FastAPI | cerebro-auth; FastAPI
↓
Data :: PostgreSQL 17; four schemas, pgvector | Redis; current step of each run
```

- Every client ends up at the same four APIs, with a bearer token. The rules live in the APIs, not in the clients.
- The command line and the local MCP server reach the APIs through the gateway. The MCP server of the gateway calls them over the internal network.
- The memory, documents and flows services do not call each other or `cerebro-auth`. They read the identity tables directly in the database.
- Everything runs as containers from one `compose.yaml`. Only the gateway has to be reachable from outside.

## Where to read next

- [Repository layout](/docs/architecture/repository) and the [four layers](/docs/architecture/four-layers) of a feature.
- [The path of a request](/docs/architecture/request-path), [authentication](/docs/architecture/authentication) and the [data model](/docs/architecture/data-model).
- Inside each module: [memory retrieval](/docs/architecture/memory-retrieval), [documents](/docs/architecture/documents), the [flow engine](/docs/architecture/flows-engine) and the [portal](/docs/architecture/portal).
- The project: the [gateway](/docs/architecture/gateway), [tests](/docs/architecture/testing), [releases](/docs/architecture/releases) and [contributing](/docs/architecture/extending).
