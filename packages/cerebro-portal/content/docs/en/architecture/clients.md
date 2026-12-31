# Command line and clients {#clients}

`cerebro-clients` is the HTTP library that the command line and the MCP server share. `cerebro-cli` is the `cerebro` command.

## The clients {#library}

`BaseClient` (`base.py`) wraps a synchronous `httpx` client: it adds `Authorization` and `X-Agent-Name`, uses a 30 second timeout, raises `CerebroAPIError` or `CerebroConnectionError` and streams downloads to a file. `MemoryClient`, `DocsClient`, `FlowsClient`, `PlannerClient`, `HooksClient` and `AuthClient` add one method per endpoint.

## Finding the server and the token {#configuration}

```mermaid
flowchart TD
    u["Service URL"] --> e{"CEREBRO_X_URL set?"}
    e -->|"yes"| use["Use it"]
    e -->|"no"| s{"Saved sign-in with URL?"}
    s -->|"yes"| gw["URL plus /api/SERVICE"]
    s -->|"no"| local["Local default port"]
```

The token is `CEREBRO_TOKEN`, else the saved one. The agent name is `CEREBRO_AGENT_NAME`, else `cerebro-client`. The older `KNOWLEDGEOS_*` variables still work for memory. The local defaults are the ports `compose.yaml` publishes: 8005 for memory, 8006 docs, 8007 flows, 8008 auth, 8009 planner, 8011 hooks and 8012 calendar. A download (`backup`) is written aside and renamed when it is complete.

## Saved sign-in {#sign-in}

`cerebro login` validates the token or password first, then writes `~/.cerebro/config.json` (`token`, `kind`, `url`, `user`, `expires_at`) readable only by the owner where the system allows it. `cerebro logout` also closes the session on the server if it is a session.

## The command tree {#commands}

`main.py` builds an `argparse` tree: `memory`, `docs`, `flows`, `planner`, `hooks`, `calendar`, `auth`-related commands, `size`, `backup`, `restore`, `token`. Each leaf sets `func` to a function such as `memory_commands.cmd_search(args, *, client=None)`; the optional client is how tests inject a fake one. Errors go to standard error with exit status 1.

## Interactive mode {#interactive}

When standard input and output are terminals, `interactive.py` walks that same parser: it shows menus for subcommands and asks for missing arguments, with secrets hidden. `--no-interactive` or `CEREBRO_NO_INTERACTIVE` turns it off, so scripts get an error instead of a prompt. A new command appears in the menus by being added to the parser.

## Local commands {#local}

The command line also loads `.env.production` and then `.env` of the current repository without overwriting the environment. `backup` downloads a `pg_dump` through `cerebro-auth` and works against any server. `restore` runs `psql` with `docker compose exec`, so it needs a checkout, runs in one transaction and expects an empty database.

The released binaries are built with PyInstaller. Users install them as described in [the command line](/docs/cli/install).
