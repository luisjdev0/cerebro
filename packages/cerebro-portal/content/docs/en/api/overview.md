# The cerebro API

Six services behind one address. The sidebar lists every endpoint, and **Try it**, on the right of each one, runs it against this instance.

## Services

| Service | Base address | What it holds |
|---|---|---|
| Memory | `/api/memory` | Memories and contexts |
| Documents | `/api/docs` | Markdown documents with their history |
| Flows | `/api/flows` | Step by step processes |
| Planner | `/api/planner` | Projects, stages and tasks |
| Hooks | `/api/hooks` | Scheduled webhooks and commands (administrators) |
| Calendar | `/api/calendar` | Calendars, events, imports and feed links |
| Access | `/api/auth` | Users, groups and tokens |

Each service publishes its own OpenAPI document at `/api/<service>/openapi.json`, which is where these pages come from.

## Authentication

Every call carries a token in a header, except the health checks and signing in:

```
Authorization: Bearer <token>
```

A token is created in the [web portal](/docs/web-portal/administration), with the [command line](/docs/cli/access) or with the API itself. Signing in with a name and password, at `POST /api/auth/login/password`, returns a session token. What a token can see and do depends on its [access](/docs/concepts/users-groups-tokens).

## Errors

An error is a JSON object with the reason in `detail`.

| Code | Meaning |
|---|---|
| 401 | The token is missing or not valid |
| 403 | The token does not reach that module, context or category |
| 404 | It does not exist, or you cannot see it |
| 409 | It clashes with what is there, such as a name already taken |
| 422 | What was sent does not have the expected format |
| 413 | The request body is too large |
| 429 | Too many failed sign-ins: wait and try again |

## A first call

```
curl https://your-cerebro/api/memory/contexts \
  -H "Authorization: Bearer $CEREBRO_TOKEN"
```
