# Users, groups and tokens commands

For administrators.

## Users

```bash
cerebro user list
cerebro user create <name> [--email EMAIL] [--access-level user|owner|admin] [--password]
cerebro user set-password <name>
```

`--password` asks for it; `--password-stdin` reads it from standard input. The level is `user` unless stated.

## Groups

```bash
cerebro group create <slug> [--name TEXT]
cerebro group set-scopes <slug> --modules memory,docs,flows,planner,hooks,calendar
                         [--memory-contexts a,b] [--docs-categories c] [--flows-categories d] [--planner-projects e] [--calendars id,id]
cerebro group add-member <slug> <user>
```

`set-scopes` replaces what the group had.

## Tokens

```bash
cerebro token create <name> --scopes read,write --user <user>
cerebro token create <name> --scopes read --user <user> --modules docs --docs-categories ops
cerebro token revoke <name>
```

A token belongs to a `--user`, or is a service token with `--access-level owner|admin` (`owner` also needs `--modules`). A user's token can be narrowed with `--modules`, `--memory-contexts`, `--docs-categories`, `--flows-categories` and `--planner-projects`; an administrator's cannot. The scopes are `read` and `write`. The secret is printed once.

To list tokens or switch one off for a while, use the [portal](/docs/web-portal/administration#tokens).

See [what each role sees](/docs/concepts/roles).
