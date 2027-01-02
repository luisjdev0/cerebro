# The four layers {#the-four-layers}

A feature of a module goes through the same layers in the same order. The rules are written once, in the endpoint, so every client behaves the same.

## The layers {#layers}

```mermaid
flowchart TB
    m["1. SQL migration: packages/PACKAGE/<br/>db/migrations"] --> e["2. Endpoint: api.py, all the rules"]
    e --> c["3. Client method: cerebro-clients"]
    c --> t["4a. MCP tool: cerebro-mcp/server.py"]
    c --> k["4b. Command: cerebro-cli"]
    e --> p["Portal screen: calls the endpoint directly"]
```

## Migration {#migration}

Numbered files such as `005_category_creator.sql`. When a service starts, `apply_migrations` in its `db.py` creates `schema_migrations` if missing, then runs each file it has not recorded, in name order, one transaction per file together with its record. A released migration is never edited: a change is a new file. In `cerebro-memory` the text `{{EMBEDDING_DIM}}` is replaced by the configured dimension before running.

## Endpoint {#endpoint}

The endpoint validates the input (Pydantic models), authorizes (`require_scope`, module scope, ownership) and runs the SQL. It also carries the texts of the [API reference](/docs/api/overview): `summary`, `description`, tag and a description per parameter and field. Do not add `from __future__ import annotations` to an `api.py` that declares dependencies inside `create_app()`: FastAPI can no longer resolve them.

## Client {#client}

One method per endpoint in `memory_client.py`, `docs_client.py`, `flows_client.py` or `auth_client.py`:

```python
def list_contexts(self):
    return self._request("GET", "/contexts").json()
```

`BaseClient` raises `CerebroAPIError(status_code, detail)` with the message of the server, and `CerebroConnectionError` when it cannot connect.

## Tool and command {#adapters}

Thin adapters. An MCP tool returns errors as `{"error": "..."}` so that the model can read them, and never lets an exception through. A command prints the error and exits with status 1.

## Not every feature has four {#exceptions}

Some things stop at the API, for example what only the portal needs. Backup has a command but no MCP tool, because a database dump has no place in the context of a model. Passwords have no MCP tool either: a secret must not pass through a model.

A worked example naming every file is in [contributing](/docs/architecture/extending#endpoint).
