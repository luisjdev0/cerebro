# MCP server {#mcp-server}

`cerebro-mcp` exposes the ecosystem as tools for a model. Code: `server.py` (tools) and `http.py` (remote transport). The tools are documented for users under [agents](/docs/agents/connect).

## Two transports, one server {#transports}

| | stdio | Streamable HTTP |
|---|---|---|
| Entry point | `cerebro-mcp` (`server.main`) | `cerebro-mcp-http` (`http.main`) |
| Who | One person, on their machine | Many callers, one process |
| Token | From the environment or the saved sign-in | The `Authorization` header of each request |
| State | One client per service | Stateless, JSON responses, path `/mcp` |

Over HTTP the environment token is never used. DNS rebinding protection is off, because a proxy forwards any `Host` and every call needs a token anyway.

## The path of a tool call {#call}

```mermaid
sequenceDiagram
    participant C as Model client
    participant H as Bearer middleware
    participant T as Tool function
    participant X as _ClientProxy
    participant A as cerebro API
    C->>H: tools/call with Bearer
    alt no token or rejected token
        H-->>C: 401 with WWW-Authenticate
    else accepted
        H->>T: run tool
        T->>X: _memory.search
        X->>X: client of this token
        X->>A: HTTP with the same token
        A-->>T: JSON or error
        T-->>C: compact result or error field
    end
```

- `token_is_rejected` asks `cerebro-auth` (`POST /login`) and caches accepted tokens for 30 seconds. A real HTTP 401 is what makes a connector use its refresh token. If auth cannot be reached the request continues and the APIs decide.
- `_ClientProxy` keeps one client per token, at most 64, so two callers never share an identity.

## Tools {#tools}

`@_tool` registers a function, using its docstring as the description the model reads. The families are `memory_*`, `docs_*`, `flow_*`, `auth_*` and `content_size`. There are no password tools.

## Answers made for a model {#answers}

- Errors are returned as `{"error": "..."}` with a text the model can act on, never as exceptions. A missing context lists the existing ones.
- Memories drop empty fields, the source and default values. Zero counts are omitted.
- `docs_get` returns the outline instead of a document longer than 12000 characters, so the model asks for a section. A followed redirect is flagged.
- When a search is ambiguous, the server remembers the disambiguation id per caller. If the next `memory_search` names a context, it resolves it, which is how the engine [learns](/docs/architecture/memory-retrieval#learning).

## Adding a tool {#adding}

Add a function with `@_tool` in `server.py` that calls the client and catches its errors, a test in `tests/test_server.py`, and describe it in `skills/cerebro/`.
