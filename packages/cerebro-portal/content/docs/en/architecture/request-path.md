# The path of a request

What happens between a client and the database.

## Through the gateway {#gateway}

```diagram
Client :: GET /api/docs/documents; Authorization: Bearer token
↓
Your proxy :: TLS; optional, outside cerebro
↓
Gateway :: Removes /api/docs; picks the service
↓
cerebro-docs :: 1. Who is it; 401 | 2. May it do this; 403 | 3. Which content; filtered query
↓
PostgreSQL :: cerebro_docs; data | cerebro_auth; identity, read only
```

1. The service takes the token from the header. If it is not the root token, it looks up its hash in `cerebro_auth`, and rejects it if it is unknown, revoked, switched off or expired.
2. It checks the scope of the token (`read` or `write`), its access to the module and, where it applies, to the context or category asked for.
3. It adds the ownership condition to the query itself, so content the caller may not see is never read into a list. A document that belongs to someone else answers like one that does not exist.

## Through MCP {#mcp}

```diagram
Connector :: MCP over HTTP; POST /mcp
↓
Gateway :: forwards /mcp
↓
cerebro-mcp :: Checks the token; stateless | Tool; calls cerebro-clients
↓ same token
Service :: the same three checks
```

The MCP server of the gateway keeps no token of its own: it forwards the one of each request, so a caller can do exactly what that token allows. The local server (stdio) uses the token of your environment or of your saved sign-in, and goes through the gateway like any other client.
