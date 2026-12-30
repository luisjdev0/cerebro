# The four layers

A feature of a module goes through the same layers, in this order. The logic lives in one place, so every client behaves the same.

## The layers {#layers}

```diagram
1 :: SQL migration; packages/<package>/db/migrations
↓
2 :: FastAPI endpoint; api.py, all the logic
↓
3 :: Client method; cerebro-clients
↓
4 :: MCP tool; cerebro-mcp | Command; cerebro-cli
```

## Migration

Numbered SQL files. Each service applies the pending ones of its own schema when it starts, and records them in its `schema_migrations` table. A migration that was released is never edited: a change is a new file.

## Endpoint

Validation, permissions and rules are here. Do not add `from __future__ import annotations` to an `api.py` that declares nested dependencies: it breaks how FastAPI resolves them.

## Client

It builds the request and returns the response. An error keeps its status code and the message of the server.

## Tool and command

Thin adapters. An MCP tool returns errors as `{"error": "..."}` so that the model can read them, and never lets an exception through.

## Not every feature has four

Some things stop at the API, for example what only the portal needs. Backup has a command but no MCP tool, because a database dump has no place in the context of a model.
