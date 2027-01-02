# CLAUDE.md

Guide for Claude Code (or any agent) working in this repository.

## What this repo is

Monorepo for the **cerebro** ecosystem (`luisjdev0/cerebro`): a set of self-hosted
services that give a model persistent memory, complete documents, and workflows
("traffic light" pattern) — meant to be used via MCP or CLI. It is not a
single-user product: anyone can clone the repo, deploy their own instance, and
(if they fork) modify it.

Modules (each an independent Python package under `packages/`):

| Package | What it is | Internal port |
|---|---|---|
| `cerebro-memory` | Semantic/episodic/procedural/decision memory, with a Context Engine (automatic scoping) | 8000 |
| `cerebro-docs` | Complete markdown documents, categories, versioning, redirects | 8000 |
| `cerebro-flows` | Step-by-step workflow execution engine ("traffic light"), Redis + Postgres | 8000 |
| `cerebro-planner` | Projects, ordered stages and tasks (kanban board); progress and stage state derived from the tasks | 8000 |
| `cerebro-hooks` | **Administrators only**: webhooks and commands that run once or by cron. Commands run in `cerebro-hooks-runner`, a separate container with no credentials, off by default (compose profile `hooks-runner`) | 8000 |
| `cerebro-auth` | Owns the shared `cerebro_auth` schema (users, groups, tokens); memory/docs/flows/planner/hooks validate every request against it directly | 8000 |
| `cerebro-clients` | Shared thin httpx SDK (`MemoryClient`/`DocsClient`/`FlowsClient`/`PlannerClient`/`HooksClient`/`AuthClient`) — no business logic | — |
| `cerebro-mcp` | Single MCP server (`FastMCP`; stdio, and streamable HTTP at the gateway's `/mcp`: OAuth sign-in for connectors or a token header) exposing `memory_*`/`docs_*`/`flow_*`/`planner_*`/`hooks_*`/`auth_*` as tools | — |
| `cerebro-cli` | CLI (`cerebro <module> <subcommand>`) on top of `cerebro-clients`; interactive layer (`rich` + `questionary`) that walks the argparse tree | — |
| `cerebro-portal` | Web portal (React + Vite + TS + Tailwind, Tabdeck UI components); static SPA served by nginx behind the gateway, talks to the same APIs and session tokens | 80 (internal, via the gateway) |

Each internal API runs on port 8000 inside its container; `compose.yaml` maps
each one to a different host port via `.env` (`CEREBRO_MEMORY_HOST_PORT`, etc. —
never hardcode ports, everything is `${VAR:-default}`).

## Architecture: 4-layer pattern

Every new feature in a module follows the same path, in this order:

1. **SQL migration** (`packages/<package>/db/migrations/`) — each service has its
   own Postgres schema (`cerebro_memory`, `cerebro_docs`, `cerebro_flows`, `cerebro_planner`, `cerebro_hooks`), all in
   the **same** shared Postgres instance (`pgvector/pgvector:pg17`).
2. **FastAPI API** (`packages/<package>/src/<package>/api.py`) — token auth
   (`Authorization: Bearer`). memory/docs/flows/planner/hooks validate every request by reading
   the shared `cerebro_auth` schema directly (cross-schema query, same Postgres,
   no network hop) — see "Auth model" below. `cerebro-auth` itself is the one
   service that owns token/user/group management (`POST /tokens`, `/users`,
   `/groups`, `/login`, `/login/password`, `/logout`).
3. **Client in `cerebro-clients`** — one method per HTTP endpoint, zero business
   logic, just payload translation.
4. **MCP tools in `cerebro-mcp/server.py`** (and mirrored commands in
   `cerebro-cli`) — each tool is a thin adapter: calls the client, translates the
   result or exception to `{"error": "..."}`. No business logic here either —
   that lives in the API.

`from __future__ import annotations` **must not be added** to any `api.py` that
defines nested dependencies (`Depends(get_pool)` inside `create_app()`) — it
breaks FastAPI's dependency resolution (see the fix commit in `cerebro-flows`, a
real bug already hit once).

## Testing

Each package isolates its integration tests against an ephemeral `cerebro_test`
database, via a `pytest_configure` hook in `tests/conftest.py` (**not a
fixture** — `api.py` instantiates `app = create_app()` at module level, which
caches `get_settings()` during pytest's *collection* phase, before any fixture
gets to run). The hook drops/recreates `cerebro_test` and overrides
`DATABASE_URL`/`REDIS_URL` before any test module is imported. Without a
reachable Postgres/Redis, suites skip cleanly (they don't fail).

```bash
pip install -r requirements-dev.txt   # once, from the root: never one package alone
cd packages/<package>
pytest
```

Python dependencies are pinned: after changing those of a `pyproject.toml`, run `python scripts/lock_python.py`
(needs `uv`) and commit the locks. GitHub Actions are pinned to commit ids.

## Expected workflow (important, not just a suggestion)

- **All new development goes on a branch** (one per phase, versioned), never
  straight to `main`, and reaches `main` through a PR that only the owner approves.
- **Until v4.0, work lands on `release/4.0`, not on `main`.** Each roadmap change goes on its own
  branch and is merged into `release/4.0` once CI is green. `release/4.0` gets its PR to `main` when
  the roadmap is done, or earlier only if the owner asks. Changelog entries stay under
  `[Unreleased]` until then (a new version heading on `main` publishes a release).
- **Every change updates the docs and `CHANGELOG.md`** (README, DEPLOY,
  `docs/technical-manual.md`, `docs/user-manual.md`, this file when conventions change).
- **`README.md` is the front page of the repository and must be kept current.** A new module, feature
  or screen updates its introduction, package table, diagram and links in the same change, not only
  the detailed docs.
- **The documentation site must follow the behavior.** The public pages at `/docs`
  (`packages/cerebro-portal/content/docs/`) are written by hand, in English
  (`content/docs/en/`) and Spanish (`content/docs/es/`), an exception to "everything is in English".
  Update both in the same change that alters what they describe. A Spanish heading keeps the English
  anchor (`## Heading in Spanish {#english-anchor}`), and `src/docs/docs.test.ts` fails when the two drift. They
  are public: no real hostnames, addresses or personal data. Diagrams are ```` ```mermaid ```` blocks.
  The changelog page (`server/changelog`) is `CHANGELOG.md` itself: never copy entries into its `.md`.
- **The data model pages must follow the migrations.** Any change to a table, column, constraint or index
  updates `content/docs/{en,es}/architecture/data-*.md` in the same change.
  `packages/cerebro-cli/tests/test_data_model_docs.py` compares every table and column (type, nullability,
  default) with a database built from the migrations and fails when they differ.
- **The skill must follow the MCP tools.** `skills/cerebro/` (`SKILL.md` + `references/*.md`) is
  what teaches a model to use the MCP tools, and it is not generated. Whenever you add, remove,
  rename or change the behavior of a `memory_*`/`docs_*`/`flow_*`/`planner_*`/`hooks_*`/`auth_*` tool, update the skill in the
  same change (in English) and mention it in `CHANGELOG.md`. Check that every tool in
  `cerebro-mcp/server.py` is named somewhere in `skills/cerebro/`. The copy the owner uploaded to
  claude.ai is manual: say in the PR when the skill changed so it can be re-uploaded.
- **The Postman collection must follow the API.** `docs/postman/cerebro.postman_collection.json`
  is generated from the services' OpenAPI documents. Whenever you add, remove or change an
  endpoint or a request/response contract (path, method, parameters, body or auth), run
  `python scripts/generate_postman.py` and commit the result in the same change (needs the
  API packages installed; no database). Never edit the JSON by hand. CI runs
  `python scripts/generate_postman.py --check` and fails when it is stale. The API reference of the
  documentation site (`/docs/api`) reads the live OpenAPI, but its texts are written by hand: give every
  new endpoint a `summary`, a `description` and a resource tag, and every parameter and request field a
  `description`, in the `api.py`, and their Spanish in
  `packages/cerebro-portal/content/docs/es/api-reference.json` (keyed by service + `operationId` /
  `Model.field`; `packages/cerebro-cli/tests/test_api_reference_translations.py` fails otherwise). An
  endpoint that deletes or cuts off without being a `DELETE` goes in the `DESTRUCTIVE` set of
  `src/docs/api/model.ts`, so "Try it" asks first.
- **Delete the branch once its PR is merged** (remote and local). Before deleting, confirm it has no
  unmerged commits; a branch with unmerged work and no PR is reported to the owner, not deleted.
- **The green criterion is GitHub Actions** (`.github/workflows/tests.yml`: Postgres
  17 + pgvector and Redis, every package's suite). A PR is not ready until it is green.
- **Integration tests can also run on the optional LAN test server**
  (`192.168.0.101`, SSH alias `root@192.168.0.101` or via user `luisjdev`) — a
  persistent checkout with Postgres and Redis already running. That server is **shared**
  with other projects (WordPress, RabbitMQ, an unrelated Postgres on 5432/`pgdb`)
  — check occupied ports (`ss -tln`) before starting anything new there, never
  assume a default port is free.
- **Never merge a new or large module to `main` without explicit approval** from
  the user in chat, even if all tests pass. For small, clearly low-risk changes,
  use judgment, but when in doubt, ask.
- The actual deployment (production VPS, `cerebro.luisjdev.com`) is a separate
  step, after the merge, and also requires being explicitly requested — see
  `DEPLOY.md`.

## Internal gateway (`gateway/`)

`gateway` service in `compose.yaml` (Caddy, `full` profile): routes `/api/memory`,
`/api/docs`, `/api/flows`, `/api/planner`, `/api/hooks`, `/api/auth` by prefix (`handle_path`) to each API, redirects `/api/`
to the API reference of the documentation site (`/docs/api`) and serves the MCP server at `/mcp`
(`cerebro-mcp` container, token on every request), passes `/dav` unstripped to `cerebro-calendar` (its CalDAV
server, `dav/`; app passwords only, whatever writes `events` is picked up by the triggers of `004_caldav.sql`),
redirects `/.well-known/caldav` there, keeps the old unprefixed `/memory` etc. as
aliases (under `/docs` only the docs API's own paths, listed in the `@docs_api` matcher: add new top-level
`cerebro-docs` routes there; the rest of `/docs` is the portal's documentation site), and exposes a single port (`CEREBRO_GATEWAY_HOST_PORT`). Clients/CLI/portal use the
`/api/<service>` form (`cerebro_clients.config`, the portal's `apiUrl`). Meant so an external Caddy (a VPS or anyone
else's) only needs one `reverse_proxy` instead of one block per service. Any new
module added to the ecosystem must add its own `handle_path` in
`gateway/Caddyfile`, instead of forcing whoever deploys it to touch their own
reverse proxy.

## Auth model (`cerebro_auth` schema)

A single shared schema (`packages/cerebro-auth`) backs authentication for all
content services. Two gates apply per request, independent of each other:

1. **What's visible** — `allowed_modules` (which of memory/docs/flows/planner a token can
   touch at all) + `module_scopes` (fine-grained contexts/categories/projects within a
   module). `access_level` (`user`/`owner`/`admin`, on `users` if the token has one,
   else a fallback column on the token itself) controls how this resolves: `admin`
   ignores `module_scopes` entirely; `owner` inherits the union of their groups'
   `group_scopes`, narrowed (never widened) by anything the token adds on top;
   `user` uses the token's own values as-is, and NULL `allowed_modules` on a token with a
   `user_id` means every module.
2. **Who owns it** — `owner_user_id` on `memories`/`documents`/`flow_definitions`/`tasks`
   (who created it). `user` sees only their own; `owner` sees everyone who shares a
   group with them (via `user_groups`); `admin`/root sees everything. This is
   separate from gate 1 and stacks on top of it. One exception widens **reads only** for
   `user`: the categories/contexts/projects a group of theirs names one by one (a whole-module grant
   adds nothing); writing still needs ownership. Every new read endpoint must use the read
   gate (`read_filter`, `apply_read_filter`, `read_condition`), every write one the owner gate. Memory's `disambiguation_log` and
   `context_preferences` follow it too (learning belongs to whoever triggered it).

Contexts, document/flow categories and planner projects have a `created_by_user_id`: only that user or an
`admin`/root may modify them (`Principal.may_modify`; group `owner` access does not count).
Adding content to them is not modifying them, and a row with no creator is admin-only.

**`cerebro-hooks` is for administrators only. No one else has any permission on it, not even to read**:
`owner` and `user` get `403` whatever their groups or token say, and no group or module grant opens it. A new
endpoint, tool, command or portal screen of this module must keep that. Administrators' agents (MCP included)
do manage hooks: the owner's decision. A token narrows as usual (its own module list without `hooks`, or no
`write` scope).

**Project spaces** are a deliberate exception to gate 2: a planner project owns a memory context and a
document category, and whoever can use the project has full read and write inside them, including other
people's memories and documents. Token scopes still narrow it, and a context or category that is only linked
keeps the usual rules. The planner manages a project's space only through the SQL functions memory and docs
publish for it (`project_space_*`), the one exception to modules never reaching into each other's data.

The root token (`.env`'s `API_TOKEN`) still bypasses both gates with no DB row, same
as before unification. Token/user/group management (`cerebro token create`,
`cerebro user create`, `cerebro group ...`, MCP `auth_*` tools) lives exclusively in
`cerebro-auth` — memory/docs/flows/planner/hooks only read the schema, they don't write to it.
`cerebro login` (`--token`, or `--user` + password) persists credentials to
`~/.cerebro/config.json`, which `cerebro-clients` reads as a fallback below
environment variables.

**Password login** (`users.password_hash`, argon2id): `POST /login/password` mints
a *session token* — a normal `api_tokens` row named `session:<user>:<hex>` with
`expires_at` (default 12 h). Every service's token lookup must keep the
`expires_at IS NULL OR expires_at > now()` check (a new service that reads
`cerebro_auth.api_tokens` has to add it). **CLI and MCP logins do not expire**: `POST /login/password` with
`remember: true` (what the CLI sends, and so the stdio MCP that reuses its saved login) mints a session
with no `expires_at`, and OAuth refresh tokens have none either (migration `006`). This is the owner's
decision: they end only when revoked. Attempt limits (5 failures per account
and client address → 15 min `429`, plus per-account and per-address ceilings, `throttle.py`), generic `401` for every bad-credential case, no MCP tool handles
passwords (a secret must not pass through a model).

**Sessions** carry `api_tokens.origin` (`portal`/`cli`/`mcp`, migration `007`; NULL = unknown): a new way of
minting a session must set it. An OAuth connection is identified by `oauth_refresh_tokens.connection_id`, and
anything that ends sessions must delete the refresh tokens too. `/me*` (`account.py`) acts only on the caller's
own identity, writes need a session token, and closes and OAuth grants take `lock_account`.

**App passwords** (`cerebro_auth.app_passwords`, `/me/app-passwords`) exist only for CalDAV: one per device,
stored as SHA-256, accepted by nothing but `/dav` (`app_password_check`), never handled by an MCP tool, and
revoked by a password change or reset and by deactivation (`passwords.revoke_app_passwords`).

**Master user**: `ADMIN_USER`/`ADMIN_PASSWORD` in `.env` define a user that lives only in the
environment (checked on every password login like the root token, never stored; `passwords.py`).
It gets an `admin` session token with no user row. The root token is not a login, so this is how
a fresh deployment gets someone who can sign in to the portal; rotate it by editing `.env` and
restarting `cerebro-auth`, which also closes the master's sessions and connectors.

Administrators are never limited by module, context, category or project, and `POST /tokens` refuses to try. A new
service token (no user) is `owner` or `admin`, never `user`.

**asyncpg does not auto-decode `jsonb` columns** — always `json.loads()` a
`module_scopes`/similar column read if it comes back as `str` (no codec is
registered anywhere in this monorepo); a real bug from skipping this shipped in two
services before being caught in live testing.

## OAuth for MCP connectors

`/mcp` must work for clients that cannot send a header (claude.ai, ChatGPT, Cursor, any provider): adding the
connector opens a sign-in page and registers the token. `cerebro-auth` (`oauth.py`, migration
`004_oauth.sql`) is the OAuth 2.1 authorization server (code + PKCE S256, DCR restricted by
`OAUTH_REDIRECT_ALLOWLIST`, empty = any provider); the access token is a normal session token, so no other service
changes. Discovery lives at the gateway root (`/.well-known/oauth-*`), the 401 of `/mcp` points
to it, and `cerebro-mcp` turns an expired token into an HTTP 401 so connectors refresh. Header
bearer tokens keep working for Claude Code and scripts. The external URL is `CEREBRO_PUBLIC_URL`.

## Conventions

- **Everything in the repo is in English**: commit messages, PR titles and bodies,
  code, comments, docs, CHANGELOG and every user-facing string of the CLI (the CLI
  is English-only; there is no i18n layer). Check `git log` and follow the existing
  style before writing a commit.
- **Config**: `pydantic-settings`, one `config.py` per package, sensible
  defaults + environment variable overrides. Never hardcode URLs/ports/tokens.
- **Errors in MCP tools**: always `{"error": "<message>"}`, never let a raw
  exception propagate to the model.
- **"Earn your complexity"**: don't build infrastructure (local classifier, eval
  harness, new services) before there's real evidence it's needed — several
  design decisions in this project cite this criterion explicitly.
- **Hidden** (`hidden`) and **locked** (`locked`, `cerebro-docs` only today)
  categories/contexts: used for supporting content that shouldn't show up in
  normal listings (e.g. reference prompts for flows). Don't invent new hidden
  categories without a real reason.

## Versioning

SemVer (`MAJOR.MINOR.PATCH`) at the repo level, with git tags. Notable changes go
in `CHANGELOG.md` ([Keep a Changelog](https://keepachangelog.com) format) under
`[Unreleased]` until the next release.

A release also sets `version` in `packages/cerebro-portal/package.json` to the new heading (the portal
shows it in the sign-in footer, and its Docker build only sees that folder).
`src/lib/version.test.ts` fails in CI when the two differ.

## License

MIT (see `LICENSE`). As long as the project has a single author (Jose Luis Ortiz
Sánchez), his copyright lets him relicense future versions if he decides to —
what's already published under MIT stays MIT for anyone who already has that
copy. If external contributions (third-party PRs) are ever accepted, that
flexibility is lost for the code they contribute, unless there's a contributor
license agreement in place.

## Work in progress / recent decisions not implemented yet

See `luisjdev-pendientes/ecosistema-cerebro` in `cerebro-docs` for the detailed,
up-to-date state of everything pending. Summary of the most relevant items as of
this writing:

- **Auth unification + user system — DONE**, merged to `main`. See "Auth model"
  above. Password login shipped in 1.A (v2.7.0): see "Auth model".
- **Remote backups — DONE**. `POST /backup` on `cerebro-auth` (admin-only) streams
  a full `pg_dump` of the whole shared Postgres instance straight to the client
  (`StreamingResponse`, no buffering, no JSON envelope — same as a browser
  download). `cerebro backup` downloads from it instead of shelling out to
  `docker compose exec`, so it works against any deployment the caller has an
  admin token for. Extraction only — no restore, no scheduling, no MCP tool
  (same rationale as `docs import-markdown`: dumping raw SQL into a model's
  context has no sane use case). The runtime image installs
  `postgresql-client-17` via the PGDG apt repo (codename read from
  `/etc/os-release`, not hardcoded — the base image's own Debian codename can
  change across rebuilds).
- **Standalone CLI installer — DONE**. First GitHub Actions workflow in the repo
  (`.github/workflows/release-cli.yml`, tag-triggered, Linux+Windows matrix)
  builds generic `cerebro` binaries with PyInstaller and publishes them to GitHub
  Releases. It runs **automatically** when a merge to `main` brings a new
  `## [X.Y.Z]` heading to `CHANGELOG.md` (tag created by the workflow; no manual
  tagging). Deploying the services to the VPS stays a separate, explicit step. `gateway/install/install.sh`/`install.ps1` (served statically by the
  gateway at `/install/*`) download the right one for `CEREBRO_REPO` (default
  `luisjdev0/cerebro`, so a fork points at its own Releases) and place it on the
  PATH. Deliberately minimal: the script only installs the binary — it does not
  know this deployment's URL or any token, and does not touch
  `~/.cerebro/config.json` itself. Configuring the CLI is a separate, manual step
  with the already-implemented `cerebro login` (interactive, or `--user`/`--token` plus `--url <gateway>`).
