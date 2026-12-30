# Authentication {#authentication}

How a caller proves who it is. What it may then do is [authorization](/docs/architecture/authorization). The tables are in the [access data model](/docs/architecture/data-access).

## Tokens {#tokens}

Every request carries a bearer token. `cerebro-auth` creates them as `cbra_` followed by 32 random bytes (`secrets.token_urlsafe(32)`). Only the SHA-256 hex digest is stored, so a lost token cannot be recovered. The high entropy of the token is why a fast hash is enough here and argon2id is used for passwords.

| Kind | How it is made | Expires |
|---|---|---|
| Root | `API_TOKEN` of the environment, no database row | Never. Rotate by editing `.env` |
| API token | `POST /tokens` (admin) | Only if revoked or switched off, unless an expiry was set |
| Portal session | `POST /login/password` | `SESSION_TTL_HOURS`, 12 by default |
| Command line session | The same, with `remember: true` | Never, until revoked |
| MCP connector session | OAuth code or refresh exchange | 12 hours, renewed by the refresh token |

`api_tokens.origin` records `portal`, `cli` or `mcp`. A token works only while `revoked_at` and `disabled_at` are null, `expires_at` is null or in the future, and its user, if any, is not revoked.

## Password sign-in {#password}

```mermaid
sequenceDiagram
    participant C as Client
    participant A as cerebro-auth
    participant P as PostgreSQL
    C->>A: POST /login/password
    A->>P: account row and lock state
    alt account locked
        A-->>C: 429 before checking the password
    else wrong name or password
        A->>P: count the failure
        A-->>C: 401 with a generic message
    else correct
        A->>P: advisory lock of the account
        A->>P: insert session row in api_tokens
        A-->>C: token and expiry
    end
```

- Passwords are 10 to 256 characters, hashed with argon2id (`PasswordHasher` defaults) and rehashed when parameters change (`passwords.py`).
- An unknown name verifies a dummy hash, so the time does not reveal whether the account exists.
- After `MAX_FAILED_ATTEMPTS` (5) failures the account is locked for `LOCKOUT_MINUTES` (15).
- The master user (`ADMIN_USER`, `ADMIN_PASSWORD`) lives only in the environment. It gets an `admin` session with no user row, and its failures are counted in memory.
- Changing a password revokes the user's sessions and OAuth grants, not their API tokens.

## OAuth for MCP connectors {#oauth}

A connector that cannot send a header signs in with OAuth 2.1, implemented in `oauth.py`.

```mermaid
sequenceDiagram
    participant C as Connector
    participant M as cerebro-mcp
    participant A as cerebro-auth
    participant B as Browser of the person
    C->>M: POST /mcp without token
    M-->>C: 401 with resource_metadata address
    C->>A: GET /.well-known/oauth-protected-resource
    C->>A: GET /.well-known/oauth-authorization-server
    C->>A: POST /oauth/register
    A-->>C: client_id
    C->>B: open /oauth/authorize with code_challenge S256
    B->>A: GET /oauth/authorize
    A-->>B: sign-in or confirm page
    B->>A: POST /oauth/authorize
    A-->>B: redirect with one-time code (60 s)
    B-->>C: code
    C->>A: POST /oauth/token with code_verifier
    A-->>C: access token 12 h and refresh token
    C->>A: POST /oauth/token with refresh_token
    A-->>C: new pair, the previous session ends
```

- **Registration** is open, so redirect addresses are restricted: `https`, loopback `http`, application schemes and `OAUTH_REDIRECT_ALLOWLIST`. Clients older than a day that never got a refresh token are purged, and there is a limit of 1000.
- **Authorize** never redirects to an address it has not validated. PKCE with `S256` is mandatory. If the browser already has a portal session it offers to confirm with it. Only a live session whose `origin` is `portal` confirms: command line, connector and service tokens are refused.
- **Codes** are stored hashed and consumed with `DELETE ... RETURNING`, under the lock of the account.
- **Refresh** rotates the token and keeps a `connection_id` that identifies the connection across renewals. It is refused if the linked session was revoked or switched off. Reuse of an old refresh token is rejected but does not revoke the connection, and there is no OAuth revocation endpoint: a connection is closed from the portal.

## Ending sessions {#revocation}

`POST /logout` revokes the current session token. `DELETE /me/sessions` and `/me/sessions/{id}` (`account.py`) close the caller's own sessions and connections, deleting the refresh tokens too. An admin revokes a token with `DELETE /tokens/{name}` or switches it off with `PATCH /tokens/{id}`.
