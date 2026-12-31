# Access tools

The `auth_*` tools manage users, groups and tokens. They need the `admin` level.

## Tools

| Tool | What it does |
|---|---|
| `auth_create_user` | Creates a user: `name`, and optionally `email` and `access_level` |
| `auth_list_users` | Lists the users |
| `auth_create_group` | Creates a group: `slug` and `name` |
| `auth_set_group_scopes` | Sets the modules of a group and optionally its contexts, categories or projects. Replaces what there was |
| `auth_add_group_member` | Adds a user to a group |
| `auth_create_token` | Creates a token for a `user`, or a service token with an `access_level` (`owner` or `admin`). An administrator's cannot be limited to modules or scopes |
| `auth_list_tokens` | Lists the tokens, without secrets |
| `auth_revoke_token` | Revokes a token for good |

## Care

These tools give real access to others. The assistant should use them only when you ask.

No tool handles passwords: a password must not pass through a model. Set it in the portal or with `cerebro user set-password`.

> The secret of a new token appears once in the conversation. If you do not want it there, create the token in the [portal](/docs/web-portal/administration#tokens).
