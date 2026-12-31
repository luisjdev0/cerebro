# Users, groups and tokens

Who is calling, what they are allowed to open, and the secret that proves it.

## Users

A user has a name, a level (`user`, `owner` or `admin`) and optionally a password. Users are deactivated, not deleted; deactivating one stops all their tokens.

## Groups

A group collects users and states what they can reach: which modules (memory, documents, flows, planner, hooks, calendar) and, if wanted, only some contexts, categories or projects (never calendars, which are personal). Groups give access to users of the `owner` level. For users of the `user` level, the contexts, categories and projects a group names one by one become readable; see [roles](/docs/concepts/roles#what-a-group-gives-the-user-level).

## Tokens

Every request carries a token. A token belongs to a user, or stands on its own for a service, in which case it states its own level and modules. It has `read` or `read` and `write` permission. Its secret is shown only when it is created.

A token can be switched off and on in the portal, or revoked for good.

## Sessions

Signing in with a password creates a session token.

| Where | How long it lasts |
|---|---|
| Portal | 12 hours by default |
| Command line | Until you log out or it is revoked |
| Assistant connected by signing in | Renews itself until it is revoked |

Changing a password closes every session of that user. After five wrong passwords the account is locked for 15 minutes.

## The root token and the master user

The root token is the `API_TOKEN` of the server: full access, for setting up and emergencies. The master user is the administrator account defined in the server's `.env`. Neither is a row in the database.

## Creating them

In the portal, under **Administration**, or with the command line as an administrator:

```bash
cerebro user create ana --access-level owner --password
cerebro group create team
cerebro group set-scopes team --modules memory,docs,flows,planner
cerebro group add-member team ana
cerebro token create ana-agent --scopes read,write --user ana
```

See [what each role sees](/docs/concepts/roles).
