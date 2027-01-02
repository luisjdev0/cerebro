# Architecture {#architecture}

These pages describe how cerebro is built, for whoever wants to understand it, host it, fork it or change it. They name the files and functions, so you can go from a sentence here to the code. The code is [on GitHub](https://github.com/luisjdev0/cerebro) under the MIT license.

## Components {#components}

```mermaid
flowchart TB
    subgraph clients["Clients"]
        portal_ui["Web portal<br/>in the browser"]
        cli["cerebro<br/>command line"]
        connector["MCP connector<br/>over HTTP"]
        stdio["Local MCP server<br/>over stdio"]
    end
    gateway["gateway: Caddy, one port"]
    static["cerebro-portal<br/>nginx, static files"]
    mcp["cerebro-mcp<br/>streamable HTTP"]
    apis["FastAPI services<br/>cerebro-memory, cerebro-docs<br/>cerebro-flows, cerebro-planner<br/>cerebro-hooks, cerebro-calendar<br/>cerebro-auth"]
    pg[("PostgreSQL 17 with pgvector: seven schemas")]
    redis[("Redis: run pointers")]
    portal_ui --> gateway
    cli --> gateway
    stdio --> gateway
    connector --> gateway
    gateway --> static
    gateway --> mcp
    gateway --> apis
    mcp --> apis
    apis --> pg
    apis -->|"flows only"| redis
    apis -->|"command hooks"| runner["runner: isolated, off by default"]
```

## Design decisions {#decisions}

| Decision | What follows from it |
|---|---|
| All rules live in the APIs | The portal, the command line and the MCP tools are thin: they cannot do anything the token does not allow |
| One PostgreSQL, one schema per service | No network call between services. A full backup is one `pg_dump` |
| The content services read `cerebro_auth` directly | Each request is authorized with a query, so `cerebro-auth` is not in the path of other requests |
| No cross-schema foreign keys | Owner and creator ids are logical references. See the [data model](/docs/architecture/data-model#across) |
| Embeddings run inside `cerebro-memory` | No external AI service is needed to store or search |
| Flows are revealed one step at a time | The server holds the position of each run, so a model cannot skip a checkpoint it has not been shown |

## Vocabulary {#vocabulary}

| Term | Meaning |
|---|---|
| Context | The mandatory scope of a memory: a project, a client, an area of life |
| Category | The mandatory scope of a document or a flow |
| Principal | What a service knows about the caller after reading the token: scopes, modules, contexts or categories, owner filter |
| Root token | `API_TOKEN` of the environment. It has no database row and skips every check |
| Session token | A token minted by a sign-in. It is a normal row of `api_tokens` named `session:<user>:<hex>` |
| Run | One execution of a flow, pinned to the version it started with |

## Where to read {#where-to-read}

| If you want to | Read |
|---|---|
| Find your way in the code | [Repository layout](/docs/architecture/repository), [four layers](/docs/architecture/four-layers) |
| Follow a request | [Request lifecycle](/docs/architecture/request-path), [gateway](/docs/architecture/gateway) |
| Understand who may do what | [Authentication](/docs/architecture/authentication), [authorization](/docs/architecture/authorization) |
| Know what is stored | [Data model](/docs/architecture/data-model): [memory](/docs/architecture/data-memory), [documents](/docs/architecture/data-documents), [flows](/docs/architecture/data-flows), [planner](/docs/architecture/data-planner), [hooks](/docs/architecture/data-hooks), [calendar](/docs/architecture/data-calendar), [access](/docs/architecture/data-access) |
| Work inside a module | [Memory retrieval](/docs/architecture/memory-retrieval), [documents](/docs/architecture/documents), [flow engine](/docs/architecture/flows-engine), [MCP server](/docs/architecture/mcp-server), [command line and clients](/docs/architecture/clients), [portal](/docs/architecture/portal) |
| Run, test, release or extend it | [Configuration](/docs/architecture/configuration), [tests](/docs/architecture/testing), [releases](/docs/architecture/releases), [contributing](/docs/architecture/extending) |
