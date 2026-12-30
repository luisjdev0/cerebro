# Authentication and authorization

One identity system for every part, kept in the `cerebro_auth` schema. Only `cerebro-auth` writes to it; the other services read it on each request.

## Kinds of token {#tokens}

| Token | Where it comes from | How long it lasts |
|---|---|---|
| Root token | `API_TOKEN` in the environment. It has no row in the database | Until you change it |
| API token | Created by an administrator, for a user or for a service | Until revoked. It can be switched off and on |
| Session token | Signing in with a username and password | 12 hours by default. From the command line, until revoked |
| Connector token | Signing in when adding an MCP connector | A session token, renewed with a refresh token that lasts until revoked |

Tokens are stored as SHA-256 hashes and passwords with argon2id, so neither can be read back. Five wrong passwords lock the account for a while. The `ADMIN_USER` of the environment can sign in without existing in the database, which is how a new installation gets its first administrator.

## OAuth for connectors {#oauth}

Connectors such as claude.ai cannot be given a header, so `cerebro-auth` is also an OAuth 2.1 authorization server.

```diagram
Connector :: Calls /mcp with no token; gets 401
↓
Discovery :: /.well-known/oauth-*; where to register and sign in
↓
Registration :: Dynamic client registration; no secret
↓
Sign-in page :: Username and password; in your browser
↓
Exchange :: One-time code and PKCE; access and refresh tokens
```

The access token is an ordinary session token, so the other services need nothing special. Closing the session also revokes the refresh token.

## Two gates {#gates}

Every request passes two independent checks.

```diagram
Request :: Valid token
↓
Gate 1: visibility :: Modules; memory, docs, flows | Contexts and categories
↓
Gate 2: ownership :: Whose content; owner of each row
↓
Result :: What passes both
```

The access level of the user or token (`user`, `owner` or `admin`) decides how each gate is resolved. [What each role sees](/docs/concepts/roles) has the rules; [users, groups and tokens](/docs/concepts/users-groups-tokens) has the pieces.
