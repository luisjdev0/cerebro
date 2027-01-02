# Tokens and security

What protects an instance and what you have to take care of.

## What the server does

- Every request to the APIs and to `/mcp` needs a token. Only a hash of each token is stored.
- Passwords are stored with argon2id. Five wrong ones from one address refuse that account there for 15 minutes (there are higher limits per account and per address), and every bad login gets the same answer. Behind your own proxy, [pass the client address](/docs/server/https#client-addresses).
- [Levels, groups and scopes](/docs/concepts/roles) limit what each token can see.
- Tokens and passwords of [connected calendars](/docs/server/calendar-sync) are stored encrypted and never returned.
- Phones and computers reach calendars over CalDAV with [app passwords](/docs/concepts/calendar#devices), one per device, stored only as a hash and good for nothing else.
- Memory rejects content that looks like a secret. Documents and flows are not filtered.
- Changing a password closes the sessions of that user; changing `ADMIN_PASSWORD` closes those of the master user.
- No service starts when the root token is missing, short or a placeholder.
- [Exporting or importing a category](/docs/agents/document-tools#export-and-import) from a remote connector uses links that work once, for 10 minutes, without a token. Only a hash of each link is stored, and the gateway and the services leave it out of their logs. If your own proxy sits in front, leave the paths under `/api/docs/transfers/` and `/api/flows/transfers/` out of its logs too.
- The portal and this site load nothing from other origins (`Content-Security-Policy`).

This documentation at `/docs`, its API reference included, and the OpenAPI document of each service are public. The data behind them is not.

## The root token

`API_TOKEN` opens everything and belongs to no user. Keep it for setup and emergencies, in a password manager. To change it, edit `.env` and run `docker compose --profile full up -d`.

## Tokens for daily work

Give each assistant, script or person their own [token](/docs/cli/access#tokens), only `read` if it does not write, and for an account that is not an administrator, only the modules it needs. Then you can revoke one without touching the others.

## Checklist

- A random `API_TOKEN` and `POSTGRES_PASSWORD`.
- `.env` with permission `600` and outside Git.
- A master user with a long password; remove it from `.env` once you have other administrators.
- HTTPS in front of the gateway, and no other port open to the outside.
- `CEREBRO_PUBLIC_URL` set, and `OAUTH_REDIRECT_ALLOWLIST` if only some providers should connect.
- Assistants with their own tokens, not the root one.
- Backups scheduled, kept away from the server, and a restore tried.
