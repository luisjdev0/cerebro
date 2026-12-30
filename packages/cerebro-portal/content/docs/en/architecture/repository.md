# Repository layout

One repository holds every part. Each package under `packages/` is independent, with its own dependencies and tests.

## Folders

| Folder | What is in it |
|---|---|
| `packages/` | The eight packages, described below |
| `gateway/` | The Caddy configuration and the install scripts of the command line |
| `skills/cerebro/` | The skill that teaches a model to use the MCP tools |
| `scripts/` | Repository tools, such as the generator of the Postman collection |
| `docs/` | The manuals and the Postman collection |
| `compose.yaml`, `.env.example` | How the whole stack is run and configured |
| `.github/workflows/` | Tests and releases |

## Packages

```diagram
Callers :: cerebro-cli; command line | cerebro-mcp; MCP server
↓ use
SDK :: cerebro-clients; HTTP, no business logic
↓ calls
APIs :: cerebro-memory | cerebro-docs | cerebro-flows | cerebro-auth
```

`cerebro-portal` is apart: it is written in TypeScript and calls the APIs itself.

## What each package may do {#boundaries}

| Package | Does | Does not |
|---|---|---|
| `cerebro-memory` | Stores memories, searches them and scopes them to a context. Owns `cerebro_memory` | Write to other schemas |
| `cerebro-docs` | Documents, categories, versions and redirects. Owns `cerebro_docs` | Write to other schemas |
| `cerebro-flows` | Validates and runs flows. Owns `cerebro_flows` and the run pointers in Redis | Run the tools a step mentions: the caller does that |
| `cerebro-auth` | Users, groups, tokens, sign-in, OAuth and backup. Owns `cerebro_auth` | Sit in the path of other requests |
| `cerebro-clients` | One method per endpoint and error reporting | Validate, retry cleverly or decide anything |
| `cerebro-mcp` | Turns calls into client calls and returns results small enough for a model | Hold business logic or handle passwords |
| `cerebro-cli` | Commands and interactive menus on the client | Hold business logic |
| `cerebro-portal` | The web portal and this documentation | Touch the database: it only calls the APIs |

The services do not import each other. A few small things, such as reading Markdown headings, are repeated on purpose instead of creating a shared library. The one exception among callers is that the command line reuses the Markdown importer of `cerebro-memory`.
