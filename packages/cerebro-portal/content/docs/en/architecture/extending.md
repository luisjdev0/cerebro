# Contributing and extending {#contributing-and-extending}

You can fork cerebro and add what you need, or send your change back.

## How to contribute {#contributing}

1. Fork the repository and work on a branch.
2. Write code, comments, commit messages and command line messages in English. The exception is the Spanish edition of this site.
3. Add tests and run those of what you touched.
4. Note the change in `CHANGELOG.md` and update the documentation.
5. Open a pull request. It is merged once the tests pass and the maintainer approves it.

The conventions are in `CLAUDE.md`.

## Worked example: an endpoint {#endpoint}

Suppose you add `GET /contexts/{slug}/count`, the number of memories of a context.

```mermaid
flowchart TD
    a["api.py: model and route"] --> b["tests of cerebro-memory"]
    a --> c["memory_client.py"]
    c --> d["server.py: MCP tool"]
    c --> e["CLI: main.py and memory_commands.py"]
    a --> f["api-reference.json and Postman"]
    d --> g["skills/cerebro"]
```

| Step | File | What to do |
|---|---|---|
| Migration | `packages/cerebro-memory/db/migrations/` | Only if data changes. Then update the [data model](/docs/architecture/data-model) pages |
| Endpoint | `packages/cerebro-memory/src/cerebro_memory/api.py` | Response model and route inside `create_app`, with `tags=["Contexts"]`, `summary`, `description` and a description per parameter |
| Permissions | Same route | `require_scope("read")`, the context check and the read filter, so it never counts what the caller cannot see |
| Tests | `packages/cerebro-memory/tests/` | Include a caller who must not see it |
| Client | `packages/cerebro-clients/src/cerebro_clients/memory_client.py` | One method, with a test in `tests/test_memory_client.py` |
| MCP tool | `packages/cerebro-mcp/src/cerebro_mcp/server.py` | `@_tool` function, with a test in `tests/test_server.py` |
| Command | `packages/cerebro-cli/src/cerebro_cli/main.py`, `memory_commands.py` | Subparser in `_add_memory_subparser` and a `cmd_` function |
| Translations | `packages/cerebro-portal/content/docs/es/api-reference.json` | Spanish summary, description and parameters |
| Collection | `python scripts/generate_postman.py` | Commit `docs/postman/` |
| Skill and site | `skills/cerebro/`, `content/docs/` | Describe the tool and command |
| Changelog | `CHANGELOG.md` | One line under `Unreleased` |

If the endpoint deletes or cuts off something without being a `DELETE`, add it to the `DESTRUCTIVE` set of `src/docs/api/model.ts`, so the reference asks before trying it.

## Adding a module {#module}

1. A package under `packages/` with its schema, migrations, `config.py` and `auth.py`.
2. Token checks against `cerebro_auth` that reject revoked, switched off and expired tokens.
3. A `cerebro-auth` migration that accepts the new module name in the permissions of tokens and groups.
4. A service in `compose.yaml` and a route in `gateway/Caddyfile`.
5. Its client, MCP tools and commands.
6. Its portal screens, its service in the API reference and in `scripts/generate_postman.py`, and its suite in the workflow.
7. A data model page, and its pages in `PAGES` of `test_data_model_docs.py`.

## License {#license}

cerebro is under the [MIT license](https://github.com/luisjdev0/cerebro/blob/main/LICENSE): you may use, change and redistribute it, keeping the copyright notice.
