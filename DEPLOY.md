# VPS Deployment

Guide for the recommended deployment from plan_v2 §10: VPS with 4 vCPU / 8 GB RAM / 100 GB
SSD running Ubuntu 24.04 (works the same on Debian 12). The full stack is 3 containers
(Postgres+pgvector, `cerebro-memory-api` and `cerebro-docs-api`, ecosistema-cerebro.md §8)
and uses < 1.5 GB of RAM at rest.

## 1. Prepare the VPS (one time only)

```bash
# Docker Engine 25 or later + compose plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
# log out and back in for the group change to take effect

# Firewall: only SSH and HTTPS exposed
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

The Postgres (5432), `cerebro-memory-api` (8005), and `cerebro-docs-api` (8006) ports
are **not opened**: `compose.yaml` already binds them to `127.0.0.1` — only the reverse
proxy reaches them. These three are the default values; if the host already has
something occupying one of those ports (e.g. a shared server with its own Postgres on
5432), override them without touching `compose.yaml` via `POSTGRES_HOST_PORT`,
`CEREBRO_MEMORY_HOST_PORT`, `CEREBRO_DOCS_HOST_PORT` in that host's `.env` (see
`.env.example`) — adjust the reverse proxy below if you change any of them.

## 2. Clone the repo (it's private)

Simple option with a read-only deploy key:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/cerebro_deploy -N ""
cat ~/.ssh/cerebro_deploy.pub
# paste that key into GitHub: cerebro repo → Settings → Deploy keys → Add (without write access)

git clone git@github.com:luisjdev0/cerebro.git -c core.sshCommand="ssh -i ~/.ssh/cerebro_deploy"
cd cerebro
git config core.sshCommand "ssh -i ~/.ssh/cerebro_deploy"
```

## 3. Configure secrets

```bash
cp .env.example .env
# Generate a strong root token and put it in .env (root for BOTH services — §6):
sed -i "s/^API_TOKEN=.*/API_TOKEN=$(openssl rand -hex 32)/" .env
grep API_TOKEN .env   # save it in your password manager
```

There is no default root token: every API refuses to start when `API_TOKEN` is empty, shorter than
16 characters or a `change-me...` placeholder. The log says so (`docker compose logs cerebro-auth-api`).

**Also change the Postgres password.** Unlike before, it is **no longer** edited in
`compose.yaml`: it's defined once as `POSTGRES_PASSWORD` in `.env`, and `compose.yaml`
interpolates it in the three places that need it (the `postgres` service itself and the
`DATABASE_URL` injected into each API within the compose network — commit "Despliegue
VPS: password de Postgres via .env y puerto host 8005"):

```bash
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
```

If you omit `POSTGRES_PASSWORD` in `.env`, `docker compose` fails to start with an
explicit error (`define POSTGRES_PASSWORD in .env`) instead of starting with an
insecure default.

Note: if you already initialized the volume with the old password, changing it in
`.env` does not change it in the database — do it before the first startup, or use
`ALTER USER` in psql.

### Master user (portal login)

The root token (`API_TOKEN`) is not a login, so a fresh deployment needs a user who can
sign in to the portal. Define the master user in `.env` before the first startup:

```bash
sed -i "s/^ADMIN_USER=.*/ADMIN_USER=admin/" .env
sed -i "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(openssl rand -base64 18)/" .env   # min. 10 characters
grep ADMIN_PASSWORD .env                                                         # note it down
chmod 600 .env
```

The master user lives in `.env`, not in the database: it is checked on every login, like
`API_TOKEN`, so to rotate it you edit `.env` and restart `cerebro-auth`
(`docker compose --profile full up -d cerebro-auth-api`). It signs in with the normal
password login and gets an `admin` session; from there you can create the regular users and
groups in the portal. It does not show up in "Users & access" and a database user cannot take
its name. Note that `.env` is shared by all containers (like `API_TOKEN`), so keep its
permissions tight.

## 4. Start the stack

```bash
docker compose --profile full build   # downloads the embeddings model during the build (~5 min the first time)
docker compose --profile full up -d
docker compose ps                     # every service "healthy"
curl -s localhost:8005/health         # {"status":"ok"}  (cerebro-memory-api)
curl -s localhost:8006/health         # {"status":"ok"}  (cerebro-docs-api)
```

The web portal is part of the `full` profile: once it is up, open the gateway's address
(`http://localhost:8080/`, or your domain after step 5) and sign in with the master user from
`.env`. It needs no extra port or proxy block: the gateway serves it at the root.

The portal also serves the documentation at `/docs`. It is public (no sign-in), so anyone who can
reach your gateway can read it; it contains nothing about your instance.

`docker compose up -d` (without `--profile full`) still only starts `postgres` — no
change to the day-to-day flow if you run the APIs outside Docker.

## 5. HTTPS with Caddy (reverse proxy)

**Recommended: a single subdomain, via the internal gateway.** `compose.yaml` already
includes a `gateway` container (Caddy, `full` profile, see `gateway/Caddyfile`) that
routes `/api/<service>` (memory, docs, flows, planner, hooks, calendar, auth) by prefix to each internal API and exposes
everything on a single port (`CEREBRO_GATEWAY_HOST_PORT`, default `8080`) -- so your
VPS's Caddy only needs one block, no matter how many modules the ecosystem has:

```bash
sudo apt install -y caddy
sudo tee /etc/caddy/Caddyfile > /dev/null <<'EOF'
cerebro.luisjdev.com {
    reverse_proxy 127.0.0.1:8080
}
EOF
sudo systemctl reload caddy
curl -s https://cerebro.luisjdev.com/memory/health
curl -s https://cerebro.luisjdev.com/docs/health
curl -s https://cerebro.luisjdev.com/flows/health
```

Then set `CEREBRO_TRUSTED_PROXIES=private_ranges` in `.env` and recreate the gateway: sign-in limits count per client
address, and without it every client shares the proxy's. Only do this while the gateway is bound to `127.0.0.1`, and
with a proxy that writes `X-Forwarded-For` itself (Caddy does).

With this, `CEREBRO_MEMORY_URL=https://cerebro.luisjdev.com/api/memory` (same pattern for
`_DOCS_`/`_FLOWS_`/`_PLANNER_`) — `MemoryClient`/`DocsClient`/`FlowsClient` need no code changes,
since they already build the final URL by concatenating `base_url` + relative path.

<details>
<summary>Alternative: one subdomain per service (without the gateway)</summary>

If you prefer to keep each service on its own subdomain (as it was before the
gateway existed), point each one directly to its host port:

```bash
sudo tee /etc/caddy/Caddyfile > /dev/null <<'EOF'
cerebro.luisjdev.com {
    reverse_proxy 127.0.0.1:8005
}

docs-cerebro.luisjdev.com {
    reverse_proxy 127.0.0.1:8006
}

flows-cerebro.luisjdev.com {
    reverse_proxy 127.0.0.1:8007
}

planner-cerebro.luisjdev.com {
    reverse_proxy 127.0.0.1:8009
}
EOF
sudo systemctl reload caddy
```

In that case there's no need to run the `gateway` container at all.
</details>

> **No domain?** Private alternative: install [Tailscale](https://tailscale.com) on
> the VPS and on your machines; the gateway becomes accessible only within your
> tailnet via `http://<ip-tailscale>:8080` without exposing anything to the internet
> (in that case bind the gateway port to the tailscale IP or use `tailscale serve`).

The gateway also serves the public documentation site with the **API reference at `/docs/api`**
(`/api/` redirects there) and the **MCP server
at `/mcp`** (streamable HTTP, token on every request) through that same single block, and keeps
the old unprefixed `/memory`, `/docs`, `/flows`, `/auth` as aliases of `/api/<service>` (under
`/docs` only the docs API's own paths are forwarded; the rest is the public documentation site,
served by the portal). Nothing
to add in your Caddy.

**Connectors that sign in (claude.ai, ChatGPT, Cursor, any MCP client).** Adding `https://your-domain/mcp` as a
custom connector opens the cerebro sign-in page, so the discovery documents and the 401 of `/mcp`
must name your public address: set `CEREBRO_PUBLIC_URL=https://your-domain` in `.env` (no trailing
slash) and recreate `cerebro-auth-api` and `cerebro-mcp`. Providers require HTTPS with a certificate
they trust, and their servers must be able to reach `/mcp`, `/.well-known/*`
and `/api/auth/oauth/*`. After the upgrade `cerebro-auth` applies migration `004_oauth.sql` by itself. If you deploy a version with `/api` over an old server, upgrade the server
first: the CLI saved by `cerebro login` now derives `https://host/api/<service>`.

**Upgrading to the accent-insensitive document search.** `cerebro-docs-api` applies
`004_search.sql` by itself on startup: it creates the `unaccent` extension (included in the
compose image; a trusted extension, so the database owner is enough on another Postgres) and
rewrites the `documents` table once to reindex it. Back up first, as for any migration.

**Upgrading to creator and learning ownership.** The three content APIs migrate on startup
(memory `007`, docs and flows `005`). Nothing that already exists gets a creator or owner:
only admin/root can edit existing contexts and categories, and the context preferences learned
so far only help admin/root; other users learn their own from then on.

**Upgrading to 3.1.1 (security).** Rebuild all services and the portal together. `cerebro-auth`
applies `007_session_origin.sql` on startup. Portal sessions opened before the upgrade cannot
confirm an MCP connection: the sign-in page asks for the password once. Flow diagrams, sessions,
connectors and stored content are otherwise unaffected.

## 6. Update an existing VPS to this version (monorepo + schemas)

**Only applies if your VPS is running a version prior to the monorepo** (a single
`api` container on the `public` schema). If this is a new installation, skip this
section.

Starting `cerebro-memory-api` applies the `005_schema_cerebro_memory.sql` migration,
which moves all of its tables (`contexts`, `memories`, `audit_log`, `disambiguation_log`,
`context_preferences`, `memory_edges`, `api_tokens`, `schema_migrations`) from `public`
to its own `cerebro_memory` schema (`ALTER TABLE ... SET SCHEMA`, not a copy). Also, the
compose service was renamed from `api` to `cerebro-memory-api`. Follow this order:

**a) Mandatory full backup, before touching anything:**

```bash
cd ~/cerebro
mkdir -p ~/cerebro-backups
docker compose exec -T postgres pg_dump -U knowledgeos knowledgeos \
  | gzip > ~/cerebro-backups/pre-upgrade-$(date +%Y%m%d-%H%M%S).sql.gz
```

Do not continue if this command fails or produces an empty file.

**b) `git pull` and start with `--remove-orphans`:**

The service rename (`api` → `cerebro-memory-api`) means Docker Compose no longer
recognizes the old `api` container as part of the stack — it becomes orphaned, running
without `docker compose up` touching it, unless you explicitly tell it to:

```bash
git pull
docker compose --profile full build
docker compose --profile full up -d --remove-orphans
```

This is safe: the old `api` container is stateless (the data lives in the Postgres
volume, not in the container), so removing it loses nothing.

**c) Post-startup verification:**

```bash
docker compose ps                     # postgres, cerebro-memory-api, cerebro-docs-api: "healthy"; no old "api"
curl -s localhost:8005/health         # {"status":"ok"}
curl -s localhost:8006/health         # {"status":"ok"}

# Row counts moved to the new schema — should match what you had before
# the upgrade (compare them against the backup if you have doubts):
docker compose exec -T postgres psql -U knowledgeos -d knowledgeos -c "
  SELECT 'memories' AS tabla, count(*) FROM cerebro_memory.memories
  UNION ALL SELECT 'contexts', count(*) FROM cerebro_memory.contexts
  UNION ALL SELECT 'memory_edges', count(*) FROM cerebro_memory.memory_edges
  UNION ALL SELECT 'api_tokens', count(*) FROM cerebro_memory.api_tokens;
"
```

If something fails or the counts don't match, restore from the backup in step (a)
before continuing to use the system.

## 7. Tokens (don't use root for day-to-day work)

You can also do this from the web portal (administrators only): **API tokens** creates a
token (the secret is shown once), switches it on and off, or revokes it, and **Users & access**
manages users and groups. The CLI commands below do the same.

From your local machine (the CLI talks to the remote APIs):

```bash
set CEREBRO_MEMORY_URL=https://cerebro.luisjdev.com/api/memory
set CEREBRO_DOCS_URL=https://cerebro.luisjdev.com/api/docs
set CEREBRO_FLOWS_URL=https://cerebro.luisjdev.com/api/flows
set CEREBRO_PLANNER_URL=https://cerebro.luisjdev.com/api/planner
set CEREBRO_TOKEN=<your root token, the API_TOKEN from .env>

# CROSS-SERVICE token: a single secret (prefix cbr_), registered across the services
# that support it in the same operation (ecosistema-cerebro.md SS13):
cerebro token create automatizacion-x --scopes read --user automatizacion --modules memory --memory-contexts infraestructura
```

(URLs above: with the gateway from step 5. If you deployed with separate subdomains
instead, use those -- see the alternative in that same step.)

`cerebro token create` prints the secret **only once**; use it as
`CEREBRO_TOKEN`. Revoke it with `cerebro token revoke <name>`.

If `cerebro token create` fails on one service and succeeds on the other (partial
failure), the CLI reports it explicitly per service and exits with an error; retry
the same command — it safely reuses the same secret (it doesn't duplicate the
registration).

**Compatibility**: `KNOWLEDGEOS_API_URL`/`KNOWLEDGEOS_API_TOKEN` are still supported
as legacy variables, for cerebro-memory only, if some old script still uses them.

## 8. Connect your agents (local MCP → remote APIs)

The MCP server runs on YOUR machine (stdio) and talks to the VPS. It's a single
binary (`cerebro-mcp`, package `cerebro-mcp`) that exposes the tools of the
services (`memory_*`, `docs_*`, `flow_*`, `planner_*`, `auth_*`). In `claude_desktop_config.json`:

```json
"cerebro": {
  "command": "D:\\dev\\jobs\\luisjdev\\cerebro\\.venv\\Scripts\\cerebro-mcp.exe",
  "env": {
    "CEREBRO_MEMORY_URL": "https://cerebro.luisjdev.com/api/memory",
    "CEREBRO_DOCS_URL": "https://cerebro.luisjdev.com/api/docs",
    "CEREBRO_FLOWS_URL": "https://cerebro.luisjdev.com/api/flows",
    "CEREBRO_PLANNER_URL": "https://cerebro.luisjdev.com/api/planner",
    "CEREBRO_TOKEN": "<cross-service token for the agent, not the root one>",
    "CEREBRO_AGENT_NAME": "claude-desktop"
  }
}
```

None of these URLs falls back to a useful value for a remote VPS (at most they
fall back to the local development default) — always include them all explicitly.

## 9. Automatic backups (plan_v2 §9 / ecosistema-cerebro.md §9: an untested restore isn't a backup)

A single shared Postgres instance means that one `pg_dump` of the instance covers
**both** schemas (`cerebro_memory` and `cerebro_docs`) completely in a single
operation — no special per-service handling is needed.

```bash
mkdir -p ~/cerebro/backups
crontab -e
```

Add (daily backup at 03:15, keeps 14 days; the name no longer includes "knowledgeos"
— it's a backup of the full ecosystem):

```
15 3 * * * cd ~/cerebro && docker compose exec -T postgres pg_dump -U knowledgeos knowledgeos | gzip > backups/cerebro-$(date +\%Y\%m\%d).sql.gz && find backups -name '*.sql.gz' -mtime +14 -delete
```

Copy the backups OFF the VPS (rclone to a bucket/Drive, or a scheduled `scp` from
your machine). Test the restore at least once:

```bash
gunzip -c backups/cerebro-XXXXXXXX.sql.gz | docker compose exec -T postgres psql -U knowledgeos -d knowledgeos_restore_test
```

**Remote alternative**: `cerebro backup` (with no arguments) downloads the same
`pg_dump` — now covering every schema (`cerebro_memory`, `cerebro_docs`,
`cerebro_flows`, `cerebro_planner`, `cerebro_auth`) — from `POST /backup` on `cerebro-auth`
(admin-only, streamed straight to disk, no buffering the whole dump in memory).
Unlike the cron job above, this doesn't need to run ON the VPS: any machine with
an admin token and network access to the gateway can pull a backup. It writes
**outside the repo tree** (`../cerebro-backups/`, a sibling of `cerebro/`) with
`0600` permissions on the file — designed to avoid it accidentally getting
committed or being readable by other users on the system (cerebro-docs documents
don't filter content, so a dump could carry secrets pasted in by mistake).
`cerebro restore <file>` still performs the reverse restore via `docker compose
exec` (local-only, unchanged — extraction over the API has no restore
counterpart yet), with an interactive confirmation unless `--yes` is passed.

## 10. Update to a new version

```bash
cd ~/cerebro
git pull
docker compose --profile full build
docker compose --profile full up -d --remove-orphans   # migrations apply automatically on startup
```

It's safe to always leave `--remove-orphans` in: it only acts if a `git pull`
brought in a service rename or removal in `compose.yaml` (as happened once, §6);
otherwise it does nothing.

**Upgrading to 4.0 (security).** Before updating, check that `API_TOKEN` in `.env` is your own, at
least 16 characters: the services refuse to start otherwise. Rebuild everything, portal included, and
recreate the gateway (its `Caddyfile` changed). Remote images in documents are now shown as links.

4.0 needs Docker Engine 25 or later. It adds the planner, calendar and hooks services (host ports 8009, 8012 and
8011 by default): read the notes below for each before updating, and make a backup. Behind a reverse proxy, set
`CEREBRO_TRUSTED_PROXIES=private_ranges` in `.env` (section 5).

**Upgrading to the planner.** A new service, `cerebro-planner-api` (schema `cerebro_planner`, created on
startup), and a new gateway route: build everything, portal included, start with
`docker compose --profile full up -d --build` and recreate the gateway
(`docker compose --profile full up -d --force-recreate gateway`), since its `Caddyfile` changed. No new
variable is required (`CEREBRO_PLANNER_HOST_PORT`, default 8009, only if that port is taken). `cerebro-auth`
applies `010_planner_module.sql`: active administrator service tokens that named the three earlier modules get
`planner` too. Give `planner` to the groups and `owner` service tokens that should use it. Until the portal
knows the module, set it with the CLI or MCP, and do not save the access of a group that has it from the portal:
saving drops it. A script that creates an administrator token naming modules must now name all four.

**Upgrading to the calendar.** A new service, `cerebro-calendar-api` (schema `cerebro_calendar`, created on
startup), and a new gateway route: rebuild everything and recreate the gateway, whose configuration also keeps feed
secrets out of its logs. `cerebro-auth` applies `012_calendar_module.sql` and `013_personal_calendars.sql`; `cerebro-planner` and `cerebro-hooks`
each apply one migration with the function the calendar reads. To import calendars and offer feed links, add
`CALENDAR_SECRET_KEY` (`openssl rand -hex 32`) to `.env` and keep a copy of it. If another reverse proxy sits in
front, keep the path of `/api/calendar/feed/...` out of its access log.

**Upgrading to connected calendars.** `cerebro-calendar` applies `003_calendar_sync.sql` at start; rebuild the
gateway too, whose log filter now also covers `/api/calendar/oauth/callback`. It needs `CALENDAR_SECRET_KEY`.
The calendar service must be able to reach Google, Microsoft and the CalDAV servers over HTTPS. Setting up each
provider is described in `/docs/server/calendar-sync`. If another reverse proxy sits in front, keep the query of
that callback path out of its access log.

**Upgrading to CalDAV (devices).** `cerebro-auth` applies `014_app_passwords.sql` and `cerebro-calendar`
`004_caldav.sql` at start (the calendar one needs the auth one first): rebuild both, the portal and the gateway,
which now routes `/dav` and `/.well-known/caldav`. Nothing new goes in `.env`, but set `CEREBRO_PUBLIC_URL` to an
`https://` address: iPhones expect HTTPS, and it is what the portal tells people to type. A proxy in front must
pass `/dav` and `/.well-known/caldav` with the WebDAV methods (`PROPFIND`, `REPORT`, ...) and the `Authorization`
header; Caddy does by default. See `/docs/server/calendar-sync#devices`.

**Legal pages (optional).** To publish an "about" page and a privacy policy (Google asks for both to publish
an OAuth app), write them in `legal/` as `legal/README.md` says. They are public, ignored by git and read
without a restart. The gateway sends them with their text in the HTML (its `Caddyfile` and volumes changed:
recreate it when updating).

**Upgrading to hooks.** A new service, `cerebro-hooks-api` (schema `cerebro_hooks`, created on startup), and a
new gateway route: rebuild everything and recreate the gateway. `cerebro-auth` applies `011_hooks_module.sql`:
active administrator service tokens that named the four earlier modules get `hooks` too. Be aware that every
administrator token, including the one of an administrator's connected assistant, can then manage hooks. To use
secret headers set `HOOKS_SECRET_KEY` in `.env` and keep a copy outside the server: the database dump does not
include it. Commands stay off until you set `HOOKS_RUNNER_SECRET` and add the `hooks-runner` profile to every
`docker compose` command (`docker compose --profile full --profile hooks-runner up -d --build`). With Docker
installed as a snap the runner fails to start with "operation not permitted"; only then set
`HOOKS_RUNNER_NO_NEW_PRIVILEGES=false`. A script that creates an administrator token naming modules must now name
all five.

## Final security checklist

- [ ] Random root `API_TOKEN`, kept out of the repo (only in the VPS's `.env`) — it's
      the root for **both** services
- [ ] `POSTGRES_PASSWORD` changed in `.env` (not in `compose.yaml`)
- [ ] `ADMIN_USER` / `ADMIN_PASSWORD` set in `.env` (the portal's master user), `chmod 600 .env`,
      and the password rotated or removed from `.env` once regular admins exist
- [ ] `ufw` active; 5432/8005/8006/8009 NOT exposed (verify: `ss -tlnp | grep -E '5432|8005|8006|8009'` should show only 127.0.0.1)
- [ ] HTTPS working on both subdomains (or Tailscale)
- [ ] Agents using scoped tokens (cross-service or scoped to a single service), not root
- [ ] Backup cron active and a restore tested
