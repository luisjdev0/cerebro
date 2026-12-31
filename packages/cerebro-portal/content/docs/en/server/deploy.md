# Deployment

Install cerebro on a server with Docker Compose. For a quick trial on your own machine, [install and run](/docs/getting-started/install) is enough.

## Requirements

- A Linux server with Docker Engine 25 or later and the Compose plugin, and Git.
- Memory for PostgreSQL, Redis and the services; the memory service loads an embeddings model.
- A domain name, if assistants or people will reach it over the internet.

Open only SSH and the ports of HTTPS in the firewall. The database, Redis, the APIs and the gateway listen on `127.0.0.1`.

## Install

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
cp .env.example .env
chmod 600 .env
```

Set the secrets before the first start:

```bash
sed -i "s/^API_TOKEN=.*/API_TOKEN=$(openssl rand -hex 32)/" .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
```

Then write `ADMIN_USER` and `ADMIN_PASSWORD` in `.env`, and `CEREBRO_PUBLIC_URL` if you have a domain. See [configuration](/docs/server/configuration).

```bash
docker compose --profile full up -d --build
docker compose ps
curl http://localhost:8080/health
```

The first build takes some minutes because it downloads the model. Without `--profile full`, Compose starts only PostgreSQL and Redis, which is useful for development.

## The first account

`ADMIN_USER` and `ADMIN_PASSWORD` define the master user: an administrator that lives only in `.env`. The password needs at least 10 characters. The root token is not a login, so without this user nobody can sign in to a new instance.

To change the password, edit `.env` and recreate the service:

```bash
docker compose --profile full up -d cerebro-auth-api
```

## Next

1. [Put HTTPS in front](/docs/server/https).
2. [Schedule backups](/docs/server/backups).
3. Go through the [security checklist](/docs/server/security#checklist).
