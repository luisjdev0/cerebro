# Contributing and extending

You can fork cerebro and add what you need, or send your change back.

## How to contribute {#contributing}

1. Fork the repository and work on a branch.
2. Write the code, comments, commit messages and messages of the command line in English. The only exception is the Spanish edition of this documentation.
3. Add tests, and run those of what you touched.
4. Note the change in `CHANGELOG.md` and update the documentation.
5. Open a pull request. It reaches the main branch once the tests pass and the maintainer approves it.

## Adding an endpoint {#endpoint}

1. A migration, if the data changes.
2. The endpoint in `api.py`, with a `summary`, a `description`, a resource tag and a description for every parameter and field.
3. Their Spanish texts in `packages/cerebro-portal/content/docs/es/api-reference.json`.
4. The method in `cerebro-clients`, and the MCP tool and command if it applies.
5. The Postman collection, with `python scripts/generate_postman.py`.
6. The skill in `skills/cerebro/`, when a tool changes.

If it deletes or cuts off something without being a `DELETE`, add it to the `DESTRUCTIVE` set of `src/docs/api/model.ts`, so that the reference asks before trying it.

## Adding a module {#module}

1. A package under `packages/` with its own schema, migrations and `config.py`.
2. Token checks against `cerebro_auth`, rejecting revoked, switched off and expired tokens.
3. A migration in `cerebro-auth` that accepts the new module name in the permissions of groups and tokens.
4. A service in `compose.yaml` and a route in `gateway/Caddyfile`.
5. Its client, its MCP tools and its commands.
6. Its screens in the portal, its service in the API reference and in the Postman generator, and its tests in the workflow.

The rest of the conventions are in `CLAUDE.md`.

## License {#license}

cerebro is under the [MIT license](https://github.com/luisjdev0/cerebro/blob/main/LICENSE): you may use, change and redistribute it, keeping the copyright notice.
