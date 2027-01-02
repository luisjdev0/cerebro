# Request lifecycle {#request-lifecycle}

What happens between a client and the database. Every path ends in the same three checks inside a service.

## Inside a service {#inside}

1. `get_principal` (`auth.py`) reads `Authorization: Bearer`. The root token is compared in constant time and ends there. Any other token is hashed with SHA-256 and looked up in `cerebro_auth`. Unknown, revoked, switched off, expired or revoked user gives **401**.
2. It builds the `Principal`. No access to the module gives **403**.
3. `require_scope("read")` or `("write")` gives **403** when the scope is missing.
4. The route applies the context or category restriction and the ownership condition. Lists are filtered in SQL. Something reached by id that the caller cannot see answers **404**, the same as something that does not exist. See [authorization](/docs/architecture/authorization).

## From the portal {#portal}

```mermaid
sequenceDiagram
    participant S as Screen
    participant A as lib/api.ts
    participant G as gateway
    participant D as cerebro-docs
    participant P as PostgreSQL
    S->>A: api of /documents
    A->>G: GET /api/docs/documents with Bearer
    G->>D: GET /documents
    D->>P: token and user by hash (cerebro_auth)
    D->>D: require_scope read
    D->>P: SELECT with category and owner conditions
    P-->>D: rows
    D-->>A: 200 JSON
    A-->>S: typed result
```

`api<T>()` adds the token of the `cerebro.session` entry of `localStorage`. A 401 ends the session in the browser and returns to the sign-in screen. Other failures become an `ApiError` with the server's `detail`.

## From an MCP connector {#mcp}

```mermaid
sequenceDiagram
    participant C as Connector
    participant G as gateway
    participant M as cerebro-mcp
    participant A as cerebro-auth
    participant V as cerebro-memory
    C->>G: POST /mcp with Bearer
    G->>M: forwards
    M->>A: POST /login (result cached 30 s)
    A-->>M: accepted
    M->>V: tool memory_search, same token
    V->>V: get_principal, scope, filters
    V-->>M: JSON
    M-->>C: compact result
```

The MCP server of the gateway has no token of its own. A request without a token gets 401 with the address of the OAuth metadata, which is how a connector discovers how to [sign in](/docs/architecture/authentication#oauth).

## From the command line {#cli}

```mermaid
sequenceDiagram
    participant U as cerebro command
    participant L as cerebro-clients
    participant G as gateway
    participant F as cerebro-flows
    U->>L: flow start CODE
    L->>L: resolve URL and token (env, saved sign-in)
    L->>G: POST /api/flows/flows/CODE/start
    G->>F: POST /flows/CODE/start
    F->>F: get_principal, write scope, ownership
    F-->>L: run_id and first step
    L-->>U: printed result
```

The local MCP server (stdio) takes this same route through `cerebro-clients`.

## The agent name {#agent-name}

Clients send `X-Agent-Name`. `cerebro-memory` honors it only for the root token: for any other token the author recorded is the token's own name, so a caller cannot sign as someone else. See the [data model](/docs/architecture/data-model).
