# Install and run

The whole stack runs with Docker Compose behind a single port.

## Requirements

- Docker Engine 25 or later, with the Compose plugin.
- Git, to clone the repository.

## Start it

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
cp .env.example .env
```

Edit `.env` before the first start:

| Variable | What to set |
|---|---|
| `API_TOKEN` | Required. A long random string, for example from `openssl rand -hex 32`. It is the root token: full access to everything. The services do not start if it is empty, shorter than 16 characters or a `change-me` placeholder. |
| `POSTGRES_PASSWORD` | Another random string. Set it now: changing it later does not change it in an existing database. |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Your first account, to sign in to the portal. The password needs at least 10 characters. |

Then start everything:

```bash
docker compose --profile full up -d --build
curl http://localhost:8080/health
```

The first build takes a while, because the memory service downloads its embeddings model. The last command answers `cerebro gateway: ok` when the gateway is up.

Open `http://localhost:8080` and sign in with the account you defined.

## The first account

The account in `ADMIN_USER` and `ADMIN_PASSWORD` is called the master user. It lives only in `.env`, not in the database, and has the `admin` level. To change its password, edit `.env` and recreate the authentication service:

```bash
docker compose --profile full up -d cerebro-auth-api
```

The root token is not a login: without a master user, nobody can sign in to a new instance.

## Reaching it from other machines

The gateway only listens on `127.0.0.1`. To use it from elsewhere:

1. Put a reverse proxy with HTTPS in front of port 8080. One rule that forwards everything is enough.
2. Set `CEREBRO_PUBLIC_URL` in `.env` to the public address, such as `https://cerebro.example.com`, and recreate `cerebro-auth-api` and `cerebro-mcp`. Assistants that sign in through the browser need it.

The gateway port can be changed with `CEREBRO_GATEWAY_HOST_PORT`.

## Update

```bash
git pull
docker compose --profile full up -d --build --remove-orphans
```

Database migrations run by themselves when each service starts. Back up first: an administrator can download a full copy from the portal or with `cerebro backup`.

For a server, see [deployment](/docs/server/deploy).
