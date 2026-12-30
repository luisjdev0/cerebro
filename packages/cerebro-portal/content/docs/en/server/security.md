# Tokens and security

What protects an instance and what you have to take care of.

## What the server does

- Every request to the APIs and to `/mcp` needs a token. Only a hash of each token is stored.
- Passwords are stored with argon2id. Five wrong ones lock the account for 15 minutes, and every bad login gets the same answer.
- [Levels, groups and scopes](/docs/concepts/roles) limit what each token can see.
- Memory rejects content that looks like a secret. Documents and flows are not filtered.
- Changing a password closes the sessions of that user.



This documentation at `/docs`, its API reference included, and the OpenAPI document of each service are public. The data behind them is not.

## The root token

`API_TOKEN` opens everything and belongs to no user. Keep it for setup and emergencies, in a password manager. To change it, edit `.env` and run `docker compose --profile full up -d`.

## Tokens for daily work

Give each assistant, script or person their own [token](/docs/cli/access#tokens), with only the modules it needs and only `read` if it does not write. Then you can revoke one without touching the others.

## Checklist

- A random `API_TOKEN` and `POSTGRES_PASSWORD`.
- `.env` with permission `600` and outside Git.
- A master user with a long password; remove it from `.env` once you have other administrators.
- HTTPS in front of the gateway, and no other port open to the outside.
- `CEREBRO_PUBLIC_URL` set, and `OAUTH_REDIRECT_ALLOWLIST` if only some providers should connect.
- Assistants with their own tokens, not the root one.
- Backups scheduled, kept away from the server, and a restore tried.
