# Architecture

How the parts of cerebro fit together.

## Parts

Each one is an independent package under `packages/`.

| Package | What it is |
|---|---|
| `cerebro-memory` | API of memory, with the context engine |
| `cerebro-docs` | API of documents, categories, versions and redirects |
| `cerebro-flows` | API of the flow engine |
| `cerebro-auth` | Users, groups, tokens, sign-in, OAuth and backup |
| `cerebro-clients` | Thin HTTP client shared by MCP and the command line |
| `cerebro-mcp` | The MCP server |
| `cerebro-cli` | The `cerebro` command |
| `cerebro-portal` | The web portal and this documentation |

## Four layers

A feature goes through the same layers, in this order:

1. A SQL migration in the service.
2. The FastAPI endpoint, where all the logic lives.
3. A method in `cerebro-clients`, which only translates the call.
4. An MCP tool and a command of the command line, thin adapters over the client.

## Data

One PostgreSQL 17 with pgvector holds a schema per service: `cerebro_memory`, `cerebro_docs`, `cerebro_flows` and `cerebro_auth`. Flow definitions, runs and their events live in PostgreSQL; Redis holds only the pointer to the current step of each run in progress.

## Authentication

The memory, documents and flows services check each token by reading the `cerebro_auth` schema directly, without calling another service. Only `cerebro-auth` writes to it.

## Retrieval

Memory runs a vector search and a full-text search and merges their rankings. The embeddings are computed inside the service. The context engine scores contexts with rules, without a language model.

Documents use full-text search over title and content, ignoring accents, with Spanish word stems.

## Flows

The engine validates a definition when it is saved, keeps every version, and hands a run one step at a time. A run keeps the version it started with.
