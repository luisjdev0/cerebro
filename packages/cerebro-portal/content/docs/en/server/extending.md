# Extending cerebro

You can fork it and add what you need. These are the conventions of the repository.

## A new feature

Follow the [four layers](/docs/server/architecture#four-layers): migration, endpoint, client, and MCP tool with its command. Errors of an MCP tool are returned as `{"error": "..."}`.

## A new module

1. A package under `packages/` with its own schema and migrations.
2. Its API validates tokens against `cerebro_auth`, including their expiry.
3. A service in `compose.yaml` and a route in `gateway/Caddyfile`.
4. Its client in `cerebro-clients`, its tools in `cerebro-mcp` and its commands in `cerebro-cli`.

## Keep these in step

- The skill in `skills/cerebro/`, when a tool changes.
- The Postman collection, with `python scripts/generate_postman.py`, when the API changes.
- This documentation, in English and Spanish, and `CHANGELOG.md`.

The rest of the conventions are in `CLAUDE.md`.
