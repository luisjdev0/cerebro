# Comandos de usuarios, grupos y tokens {#users-groups-and-tokens-commands}

Para administradores.

## Usuarios {#users}

```bash
cerebro user list
cerebro user create <name> [--email EMAIL] [--access-level user|owner|admin] [--password]
cerebro user set-password <name>
```

`--password` la pregunta; `--password-stdin` la lee de la entrada estándar. El nivel es `user` si no se indica.

## Grupos {#groups}

```bash
cerebro group create <slug> [--name TEXT]
cerebro group set-scopes <slug> --modules memory,docs,flows,planner,hooks,calendar
                         [--memory-contexts a,b] [--docs-categories c] [--flows-categories d] [--planner-projects e] [--calendars id,id]
cerebro group add-member <slug> <user>
```

`set-scopes` reemplaza lo que tenía el grupo.

## Tokens {#tokens}

```bash
cerebro token create <name> --scopes read,write --user <user>
cerebro token create <name> --scopes read --user <user> --modules docs --docs-categories ops
cerebro token revoke <name>
```

Un token pertenece a un `--user`, o es un token de servicio con `--access-level owner|admin` (`owner` necesita además `--modules`). El de un usuario se puede acotar con `--modules`, `--memory-contexts`, `--docs-categories`, `--flows-categories`, `--planner-projects` y `--calendars`; el de un administrador no. Los permisos son `read` y `write`. El secreto se imprime una sola vez.

Para listar tokens o apagar uno por un tiempo, usa el [portal](/docs/web-portal/administration#tokens).

Consulta [qué ve cada rol](/docs/concepts/roles).
