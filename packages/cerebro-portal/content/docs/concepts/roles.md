# What each role sees

Two questions are answered on every request: which parts you can open, and whose content you see there.

## The three levels

| Level | Modules, contexts and categories | Whose content |
|---|---|---|
| `user` | What the token itself states | Only their own |
| `owner` | What their groups grant, optionally narrowed by the token | Their own and that of everyone who shares a group with them |
| `admin` | Everything, unless the token names only some modules | Everyone's |

A token can narrow what a user's groups grant, never widen it. An `owner` with no group, and no access from elsewhere, can open nothing.

## Passwords and the `user` level

A password session does not name modules of its own. For people who sign in with a password, use the `owner` level and put them in a group, or `admin` for administrators.

## Content and containers

Memories, documents and flows belong to whoever created them, and the table above applies to them. Content created with the root token or by the master user has no owner, so only administrators see it.

Contexts and categories are different: they are shared by everyone allowed to use them. Only the creator or an administrator can edit one.

## What only administrators do

- Manage users, groups and tokens.
- Delete contexts and categories.
- Read the logs and download a backup.

A service token that belongs to no user has no "own" content to be limited to: give it only the modules, contexts and categories it needs.
