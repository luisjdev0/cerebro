# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A calendar can have any colour, not only one of the eight of the palette: the last circle opens a colour picker.

Upgrading: `cerebro-planner` adds migration `007` (times of tasks). Update `cerebro-calendar` too to see them in the calendar.

### Added

- **Task times.** A task's start and due dates can each have a time of day (`start_time`, `due_time`, `HH:MM`,
  with `timezone`, an IANA name). Without one the task is all day, as before. A task with a due time is overdue
  once that moment passes, and the calendar, the subscription feed and CalDAV show it as a timed block. Available
  in the API, clients, CLI (`--start-time`, `--due-time`, `--timezone`), the MCP tools `planner_add_task` and
  `planner_update_task` (skill updated) and the portal's task panel.

### Fixed

- Searching the calendar ignores accents as well as case.
- The errors that ask to force a deletion say `force=true`, which fits the API and the MCP tools alike, instead of
  the URL form `?force=true`.
- The MCP tools say what they did not: `hooks_run` also runs a disabled hook, `calendar_save` keeps the duration
  when only the start changes, `flow_export_category` describes its download link, and an import link says
  whether it is a dry run. The skill is updated.

## [4.0.0] - 2027-01-02

Upgrading an existing instance: read the "Upgrading" notes in section 10 of `DEPLOY.md` first.

### Removed

- **The portal no longer depends on Ixchel** (`@erp/ui`), whose repository no longer answers anonymously, so a
  clean build failed. Confirmations are now `ConfirmDialog` from `tabdeck-ui`, and the theme and the sign-in
  wait are the portal's own, with the same look. The packages only Ixchel needed are gone too, and neither
  the Dockerfile nor CI needs git.

### Added

- A table cell whose text is cut shows it whole when the pointer is over it (`tabdeck-ui`).

### Added (category export and import)

- A **document category** or **flow category** can be exported as a `.zip` (`category.json` plus one Markdown
  file per document, or one YAML file per flow; current versions only, what the caller can read) and imported
  back, here or in another instance. Existing items are skipped or, when yours, replaced (kept in history);
  an existing category is never modified, and what cannot be imported is reported with its reason.
- **API** (`cerebro-docs`, `cerebro-flows`): `GET /categories/{slug}/export`, `POST /categories/import`
  (raw `.zip` body; `slug`, `name`, `code` for flows, `existing`, `dry_run`).
- **Temporary links**, for clients that cannot hold the token: `POST /categories/{slug}/export-link`,
  `POST /categories/import-link`, `GET` and `PUT /transfers/{token}`. Single use, 10 minutes, stored as a
  hash, permissions checked again when used, left out of logs. Migrations: docs and flows
  `008_transfer_links.sql`, applied on startup.
- **CLI:** `cerebro docs|flow category export|import`. **Portal:** **Export** in a category's panel and
  **Import** next to **New category**.
- **MCP:** `docs_export_category`, `docs_import_category`, `flow_export_category`, `flow_import_category`.
  The file's content never passes through the model: the local server reads and writes the `.zip`, the remote
  one hands out temporary links (set `CEREBRO_PUBLIC_URL`).
- **The skill `skills/cerebro` changed**: upload it again to claude.ai.
- Updating: rebuild and recreate the docs and flows APIs, the MCP server and the portal, and recreate the
  gateway (new routes and log filter).

### Added (legal pages of an instance)

- **An instance can publish its own "about" and privacy pages** at `/docs/legal/about` and
  `/docs/legal/privacy`, without sign-in, from `about.md` and `privacy.md` (and `.es.md`) in `legal/`, or in
  `CEREBRO_LEGAL_DIR`. The files are not part of the repository, which carries templates; without them there is
  no Legal section. The portal container mounts that folder: rebuild and recreate it when updating.
- The gateway sends those two pages **with their text already in the HTML**, inside the site's own page, so
  they are readable without JavaScript. Recreate the gateway when updating (new configuration and mounts).

### Added (calendar on phones and computers, CalDAV server)

- **`cerebro-calendar`** is a CalDAV server at `/dav/` (with `/.well-known/caldav`), so that iPhone, macOS,
  DAVx5 and Thunderbird read and change a person's calendars: one collection per calendar, ETags, incremental
  sync, and read-only calendars for tasks and project dates (per device). Writes follow the same rules as the
  API, two-way connected calendars included. What cerebro does not model is kept; what it cannot keep is
  refused. Migration `004_caldav.sql`.
- **`cerebro-auth`** app passwords (`/me/app-passwords`), one per device: they work only for CalDAV, are shown
  once, and are revoked on password change or deactivation. Migration `014_app_passwords.sql`.
- **Portal.** **Calendar › Devices** connects, lists and revokes devices.
- **Gateway** routes `/dav` and `/.well-known/caldav`: rebuild or reload it.

### Changed (series with changed occurrences)

- A series of a local calendar with single dates changed (from a device) is read-only in the portal and API,
  and can be deleted whole.

### Changed (new calendar event)

- **Portal.** In the week and day views an event is created by dragging (or clicking, or tapping) on the grid.
  **New event** now opens at the side of the calendar, with **Open in a tab** for the full form.

### Added (calendar day view)

- **Portal.** **Calendar** has a **Day** view next to Month and Week: one day by the hour.

### Added (timeline)

- **Portal.** **Planner › Timeline**: the dates of all projects, or of one, as a Gantt chart by weeks or months,
  filtered by project, status and assignee (the task's creator). Dates are changed by dragging bars, their ends
  or the project's target, where the account may edit; each bar or name opens its editor in the side panel.
- **`cerebro-planner`** `GET /timeline`: projects, stages and task dates in one read, under the same read rules,
  with `can_edit` flags. `PlannerClient.get_timeline`. No MCP tool or CLI command, and no migration.

### Changed (connect calendar)

- For an administrator, a provider that is not set up says so and its card opens it in Integrations.

### Added (connected calendars)

- Two-way synchronization of events with Google Calendar, Microsoft (Outlook) and CalDAV (Apple and others),
  chosen per calendar as two-way or read-only; the most recent change wins. Tasks, project dates and schedules
  are never sent. Removing or disconnecting deletes nothing at the provider.
- Administrators set up Google and Microsoft (certificate or secret, with expiry warnings); each person connects
  their own accounts, which nobody else reaches. API under `/integrations`, `/providers` and `/connections`,
  `cerebro calendar connect|accounts|link|integrations|...`, and `CalendarClient`.
- **Portal.** **Calendar › Connections** connects Google, Outlook and CalDAV accounts (also where the sign-in
  address has to be pasted), chooses their calendars as two-way or read-only, and manages the accounts.
  **Administration › Integrations** sets up Google and Microsoft. Events of two-way calendars can be edited and
  deleted, and those that cannot say why.
- **`cerebro-calendar`** `003_calendar_sync.sql`. `CALENDAR_SECRET_KEY` is required for it; new
  `CALENDAR_SYNC_MAX_EVENTS`. The gateway keeps the sign-in return out of its log.
- **Skill.** `references/calendar.md` changed; re-install the skill to get it.

### Changed (calendar day)

- In the month view the whole day opens its detail, not only its number.

### Added (first day of the week)

- **Account › Preferences** chooses whether the week starts on Monday or Sunday, for the calendar views,
  the date pickers and the activity chart.

### Changed (calendars are personal)

- A calendar and its events are read and written only by the user who owns it. Administrators, group `owner`
  accounts and groups no longer reach other people's; the root token keeps only calendars with no owner.
- **Groups cannot name calendars** (`422`); `cerebro group set-scopes` loses `--calendars`. `cerebro-auth`
  `013_personal_calendars.sql` removes grants written before. Tokens can still be narrowed to their user's own.
- The feed is the owner's calendar plus the published dates they can read: `include_others` is gone
  (`cerebro-calendar` `002_personal_calendars.sql`), as are `GET /calendars?mine` and `cerebro calendar list --mine`.

### Added (calendar)

- **New module `cerebro-calendar`**: events with time zones, all-day and
  recurrence, several calendars per person, and one range query that also brings planner due dates, project and stage
  target dates and, for administrators, scheduled hook runs.
- External calendars imported by `.ics` address (read-only, refreshed periodically) and a per-person subscription
  link that can be replaced. Both addresses are stored encrypted (`CALENDAR_SECRET_KEY`); downloads from private
  addresses are refused unless `CALENDAR_ALLOW_PRIVATE_URLS` is set.
- `cerebro calendar ...`, the `calendar_*` MCP tools, `CalendarClient`, and `--calendars` on token scopes.
- **`cerebro-auth`** `012_calendar_module.sql` adds the `calendar` module, to every group and active token that had
  all of `memory`, `docs`, `flows` and `planner`. **`cerebro-planner`** `006` and **`cerebro-hooks`** `002` publish
  the SQL functions the calendar reads their dates through.
- **Skill.** New `references/calendar.md`; re-install the skill to get it.
- **Portal.** A **Calendar** section: month and week views with each source shown or hidden at the side, events
  created and edited in their own tab, and **Connections** to import `.ics` calendars and manage the subscription
  link. The runs of a schedule are shown as one entry per day with their number. Calendar actions are in the search.
- **MCP.** Some tool descriptions were shortened to stay within the size limit.

### Changed (lighter deployment)

- The memory image no longer stores the embeddings model twice (about 250 MB less).
- The Python services are checked every 30 s instead of 10 s (every 2 s while starting), which removes most of
  the CPU used at rest. A service that stops answering is still marked unhealthy after about 90 s.
- **Requires Docker Engine 25 or later** (`start_interval` in `compose.yaml`).

### Changed (schedules screens)

- **Portal.** A schedule can be deleted from its history panel, after a confirmation; the list column is "When".

### Added (schedules in the portal)

- **Portal.** Hooks have screens, for administrators only, under **Schedules** ("Programaciones" in Spanish): a list
  with the active switch and the run history at the side, a tab to create and edit (webhook or command, when it runs,
  time limit, retries, test before saving) and a **Scripts** screen to upload, replace and delete `.sh` files.
- **Portal.** Editing a group keeps modules it does not offer, such as `hooks`, instead of dropping them on save.
- **Docs.** The Spanish pages use the portal's word for a hook instead of the English one.

### Changed (portal names)

- **Portal.** The Planner section is "Planificador" in Spanish and has its own icon (a schedule chart).

### Added (hooks)

- **New module, `cerebro-hooks`: scheduled webhooks and commands**, for administrators only. A hook runs once or by a
  cron expression in an IANA time zone, calls a webhook (with secret headers stored encrypted, timeout and retries) or
  runs a command or an uploaded `.sh` script, and keeps the history of its last runs. It can be previewed, tested
  before saving and run by hand. API under `/api/hooks`, `cerebro hooks ...`, and the MCP tools `hooks_list`,
  `hooks_save`, `hooks_run`, `hooks_delete` and `hooks_script`.
- **Command runner**, a separate container with no credentials, on its own network, off by default: compose profile
  `hooks-runner` and `HOOKS_RUNNER_SECRET`.
- **New settings** `HOOKS_SECRET_KEY`, `HOOKS_RUNNER_SECRET`, `HOOKS_RUNNER_MEMORY`, `HOOKS_RUNNER_CPUS`,
  `HOOKS_RUNNER_NO_NEW_PRIVILEGES`, `HOOKS_MAX_CONCURRENT`, `HOOKS_KEEP_RUNS` and `CEREBRO_HOOKS_HOST_PORT`.
- **Auth.** `hooks` is a module name. `cerebro-auth` applies `011_hooks_module.sql`: active administrator service
  tokens that named the four earlier modules get it too. A script that creates an administrator token naming modules
  must now name all five.
- **Skill.** New `references/hooks.md` (re-upload the skill to claude.ai). Several MCP tool descriptions were
  shortened to fit the new tools.

### Added (project status)

- **A project has a status** (`active` by default, `paused`, `done`, `cancelled`): `PATCH /projects/{slug}`,
  `GET /projects?status=`, `planner_update_project`, CLI `planner project update --status`. It hides and locks nothing.
- **Each person orders their own list of projects** with `POST /projects/{slug}/rank`.
- **Portal.** The projects table changes the status in the row, moves rows to order the list and filters by
  status; cards show the status. The switch "Active / Archived" is now "Current / Archived".

### Added (project spaces)

- **A project has its own memory context and document category.** Creating one without `memory_context` or
  `docs_category` creates them, named after the project (slug suffixed with `-2`, `-3`... if taken). Giving an
  existing slug only links it. Archiving the project archives its own ones, restoring restores them, and
  **deleting it permanently deletes them with all their memories, documents and history**, also when the creator
  is not an admin. `GET /projects/{slug}/deletion-preview` tells beforehand how much, and how much of it other
  people created; without `force` the deletion is refused with those counts. CLI:
  `planner project delete-preview`.
- **Portal.** A new project chooses between its own space and linking existing ones. Deleting one shows how many
  tasks, memories and documents go with it (and how many are other people's), asks for the project's name and
  offers archiving instead.
- **Full access inside a project's space (change in behavior).** Whoever can use the project (its creator,
  members of a group that names it, `owner` members of the creator's groups, admins) reads, adds, edits,
  archives and deletes inside its context and category, including what others wrote. Narrowed and read-only
  tokens gain nothing beyond their limits. The owned context and category cannot be archived, deleted,
  expired or renamed to another slug through memory or docs (`409`).
- **Linking checks the target (change in behavior).** `memory_context` / `docs_category` of a project must now
  name something that exists and that the caller can see. Projects created before keep theirs as plain links.
- New migrations: memory `013`, docs `007`, planner `004`. Upgrade all three services together; the planner
  now starts after memory and docs are healthy (`compose.yaml`). The MCP tool descriptions and the skill
  changed: upload the skill again.
- Portal: the delete confirmation says that the project's own context and category go with it, the new
  project form says they are created with it, and an owned one cannot be replaced there.

### Added (planner)

- **New module `cerebro-planner`**: projects with ordered stages and tasks (`pending`, `in_progress`, `blocked`
  with its reason, `done`), optional target date per project and per stage, optional start and due dates, and a
  reference to a memory context and a document category. Progress, the current stage and each stage's state are
  derived from the tasks. API at `/api/planner`: project list with progress, kanban board, stage view and tasks
  across projects (by project, status and due date). Projects can be archived and restored. Every status change
  of a task is recorded, with when it started and finished, for reports to come. One new service and schema.
- **Access**: `planner` is a module of `allowed_modules` and project slugs are its scopes, with the same rules as
  the others. One new `cerebro-auth` migration, which also adds `planner` to active administrator service tokens
  that named the three earlier modules. Creating an administrator token that names modules now needs all four.
  Groups and `owner` service tokens get the planner only when it is granted to them.
- MCP: eight `planner_*` tools and `planner` in `content_size`. CLI: `cerebro planner` (`project`, `board`,
  `stage`, `task`), `--planner-projects` on tokens and groups, and `planner` in `cerebro size`. The skill
  changed: upload it again.
- **Portal**: a **Planner** section with **Projects** (cards with progress, create, edit, archive and restore)
  and **My tasks** (a board across projects, filtered by project and date). A project opens in its own tab with
  its **Board** (drag and drop with mouse, touch or keyboard) and its **Stages**. Access screens, the overview
  and the search know the module. Saving a group's access from the portal no longer drops its planner grant.
  The documentation site has a page for these screens.
- The project list of the API also returns `excerpt`, `stage_count` and `current_stage.position`.
- **List view**: a project's tasks and **My tasks** as a table whose rows are reordered and change status in
  place, and **Projects** as cards or table. A project now has one order for its tasks (a board column is that
  order narrowed to a status), so a task keeps its place when its status changes. One new migration.
- **My tasks** can be reordered inside a column. The order is personal and does not change a project's
  board (`POST /tasks/{id}/rank`, `GET /tasks?order=manual`).

### Added (exact expiry and temporary contexts)

- **Expiry date and time**: memories accept `expires_at` (with a time zone, in the future) when they are
  created or edited, besides the number of days.
- **Temporary contexts**: a context can expire (`expires_at` or `expires_in_days` on create and update; creator
  or admin). From then on it behaves as archived, with that date as its archive date: computed when read, with
  nothing scheduled and nothing deleted. Restoring it makes it permanent. One new migration.
- **Portal**: an **Expiry** list in the new and edit forms of memories and contexts (Permanent, 1, 7 or 30
  days, or a date and time picked in a popup).
- MCP: `expires_at` in `memory_remember` and `memory_update`; `expires_in_days`/`expires_at` in
  `memory_create_context` and `memory_update_context` (the latter also `permanent`). CLI: `--expires-at` in
  `memory update`; the expiry options in `memory context create`/`update`. The skill changed: upload it again.
- Portal: Escape on an open dropdown list no longer closes the whole side panel or phone sheet.

### Added (portal: archive, compactions and short-term memories)

- **Archiving in the portal**: the Archived view of contexts, document categories, flow categories and flows,
  with the date and Restore; Archive in the edit panels, table rows and the flow tab (replacing the disabled
  "Coming soon" controls).
- **Compaction history** in the context panel: what each compaction replaced, before and after, and undo.
- **Expires** column in Records (sortable), the date in the memory's panel and **Make permanent**.
- The **Weight** column of the contexts, document categories and flow categories tables is sortable.
- API: `GET /contexts/{slug}/compaction/{id}` (what a compaction did), `sort=expires_at` in `GET /memories`
  and `status=archived` in `GET /flows/browse`.

### Added (short-term memories)

- **A memory can expire**: `short_term` (7 days) or `expires_in_days` when saving it. Expired memories leave
  search, listings, the timeline, relations and compaction, but are not deleted: `include_expired=true` shows
  them and editing the expiry to null makes them permanent. Statistics report them as `expired`. MCP:
  `memory_remember(short_term, expires_in_days)`, `memory_update(permanent, expires_in_days)`,
  `memory_search(include_expired)`; CLI: `memory update --expires-in-days`/`--permanent`. One new migration.
  The skill changed: upload it again.

### Added (compaction)

- **A memory context can be compacted by the calling model**: read its active memories in batches, preview,
  and apply summaries that each replace a list of memories (superseded, not deleted), in one transaction, with
  undo. Only memories the caller may write. New endpoints `GET`/`POST /contexts/{slug}/compaction` and
  `POST .../compaction/{id}/undo`, MCP tool `memory_compact` (only when the user asks, with their confirmation),
  `cerebro memory compact`, one new migration. The skill changed: upload it again.

### Added (archive)

- **Memory contexts, document categories, flow categories and single flows can be archived and restored**
  (`POST .../archive` and `.../unarchive`), by their creator or an administrator (a single flow: whoever can edit
  it). Archived things leave listings, searches, automatic context scoping, statistics and current activity
  (`include_archived=true` shows them) but stay readable by id or path, and naming a context or category still
  returns its content. Creating or editing inside one answers 409, and an archived flow starts no new runs.
  Nothing is deleted. Each service has one new migration.
- MCP: `include_archived` on the listing tools, `archived` on `memory_update_context`, `category` on
  `docs_archive`/`docs_unarchive`, and the new `flow_archive`. CLI: `archive`/`unarchive` commands for contexts,
  categories and flows. The skill changed: upload it again.

### Security

**Behavior changes to review before upgrading**

- **Administrators are never limited by module, context or category, in every service.** Existing admin tokens that
  stored a module subset now act as full administrators: revoke any that should not. Creating an admin token (service,
  or of an admin user) with a module subset or `module_scopes` is refused, in the API, the CLI, the MCP tool and the
  portal. The `write` scope is still needed to change anything.
- **New service tokens (no user) cannot have the `user` level**: create the token for a user, or choose `owner` or
  `admin`. Existing ones keep working. The skill changed (`references/auth.md`).
- Token names starting with `session:` are refused (they are reserved for sign-ins).
- Changing or removing `ADMIN_USER` / `ADMIN_PASSWORD` closes the master user's sessions and connectors at the next
  start (migration `008`; the first start after the upgrade only records them).
- Using an already rotated OAuth refresh token again, more than 30 seconds later, closes that connection (migration
  `009`).
- Failed sign-ins are limited per account and client address (5), per account (20, except from addresses that already
  signed in) and per public address (30), for 15 minutes; unknown names answer like existing ones. The counters are in
  memory, so a restart clears them, and `users.failed_attempts` / `locked_until` are no longer used.
- The gateway limits request bodies: 64 KB for `cerebro-auth`, 16 MB for everything else (`413`).
- OAuth registration accepts at most 10 redirect addresses of 2,000 characters and a 16 KB body, and 30 registrations
  an hour per public address. When 1,000 unused clients are kept, the oldest gives way to the new one.
- Redirect addresses with user information, non-ASCII or encoded hosts are refused; `OAUTH_REDIRECT_ALLOWLIST` entries
  are matched by scheme, host, port and whole path segments (no longer as text prefixes) and also apply when
  authorizing. The sign-in page names only the destination host.
- **Lists and search candidates for the `user` level only name the contexts and categories the person created,
  holds content in or is granted by name by a group**, hidden ones included. Writing by exact slug is unchanged.
- **A memory's `source` is always the authenticated caller.** What the client sends is kept in the new
  `client_source` field (migration `cerebro-memory/008_client_source.sql`). Existing rows are not changed.
- **A category could be renamed into a slug that a group grants but that did not exist**, opening other people's
  documents in it to the group. Such slugs can now only be taken by an admin, and a group can only be given
  contexts and categories that exist.
- **A flow code given by the caller must be `<category code>-<number>`**, so one category can no longer take
  the codes of another. Flows saved before keep their code, and numbering skips codes already taken.
- **Searches are bounded**: documents to 1000 characters and 50 words, memory to 2000 characters, and each
  search query to 10 seconds (503).
- **Stored text and large responses are bounded**: limits on names, descriptions, slugs, sources, notes and
  reasons; a full list or version history of more than one item stops at 5,000,000 characters (413). The CLI
  lists use `view=summary`, `GET /flows/{code}/versions` takes `view` and `version`, and the portal reads an old
  version when it is picked. Deploy the portal together with the APIs.
- **Version history of a document follows the category restriction of the token.**
- **Renaming a category no longer takes over redirects that lead to someone else's document.**
- The skill changed (`SKILL.md`, `references/`).
- **Breaking: there is no default root token.** A service does not start when `API_TOKEN` is empty, shorter than 16
  characters or a `change-me...` placeholder. Set your own, also for local development
  (`openssl rand -hex 32`). A deployment with a long token of its own needs nothing.
- **The portal and the documentation site send a `Content-Security-Policy`** and other security headers, and load
  nothing from other origins: a remote image in a document is now shown as a link. The theme script moved to
  `theme.js`.
- **The APIs no longer serve Swagger or ReDoc** (`/docs` and `/redoc` of each service), which loaded scripts from a
  CDN. `openapi.json` and the API reference at `/docs/api` stay.
- **Behind your own reverse proxy OAuth discovery announces `https`** even without `CEREBRO_PUBLIC_URL`: the gateway
  passes the forwarded scheme on. Client addresses are only taken from `CEREBRO_TRUSTED_PROXIES`.
- **Downloads and releases are checked.** Releases publish `SHA256SUMS`, and `install.sh` and `install.ps1` install
  only a binary that matches it (releases before 4.0 have none: `CEREBRO_SKIP_CHECKSUM=1`). GitHub Actions are
  pinned to commits with read-only permissions, except the job that publishes.
- **Python dependencies are pinned with hashes** (`requirements.lock` per image and for the binary,
  `requirements-dev.lock` for CI; `python scripts/lock_python.py`).
- **Install commands in the documentation could fetch unrelated `cerebro-*` packages from PyPI.** They now take
  every local package together (`pip install -r requirements-dev.txt` for development).
- A backup downloaded by the CLI is readable by its owner only from the start, and `cerebro-auth` no longer passes
  the database password to `pg_dump` on the command line.
- Updated dependencies with advisories (DOMPurify, KaTeX, i18next, Vite, Vitest and transitive ones).

**Fixed**

- Password hashing no longer blocks the authentication service.
- Parallel sign-in attempts can no longer exceed the limit.
- New settings: `TRUSTED_PROXIES`, `CEREBRO_TRUSTED_PROXIES` (gateway), `MAX_FAILED_ATTEMPTS_PER_ACCOUNT`,
  `MAX_FAILED_ATTEMPTS_PER_ADDRESS`, `MAX_REGISTRATIONS_PER_ADDRESS_PER_HOUR`. Behind your own reverse proxy, set
  `CEREBRO_TRUSTED_PROXIES=private_ranges` so the limits apply per client (see "HTTPS and reverse proxy").

### Added (web portal on phones)

- **The portal and the documentation site have a phone layout** (up to 640px wide, or a phone on its side), from the
  new one of Tabdeck UI. A bottom bar with Home, Menu and Content (and Try it / On this page in the documentation);
  a menu one level at a time with a search over screens and actions; tabs in a swipeable strip with "Close all"; lists
  as cards with their filters in a sheet; details in a sheet that can fill the screen or be swiped away; forms full
  screen with their buttons at the bottom; the phone's Back button closing panels without losing drafts; the same
  overview on Home; one row of icon buttons over a document or a flow; and field tables of the API reference as blocks. Touch targets are at least 44px on the
  main controls. Wider screens are unchanged.

### Fixed (from writing the Architecture documentation)

- **A read-only token of an admin could administer**: create and change users, groups and tokens, set passwords,
  download a backup and delete categories and contexts. All of it now needs the `write` scope.
- **A failed backup could pass as a good one.** It now answers 500, or breaks the download when it fails half way,
  and the client writes the file only once the download is complete.
- **Flows: the terminal step is delivered** with `status: "completed"` (it was `step: null`), and two calls at once
  can no longer both advance the same run (the second one gets 409). The skill changed (`references/flows.md`).
- The default URLs of the client (and so of the command line and the stdio MCP) are the ports `compose.yaml`
  publishes: docs 8006, flows 8007, auth 8008.

### Added
- The "HTTPS and reverse proxy" page has ready-to-use configurations for Caddy, nginx and Apache, and what any proxy
  in front of cerebro must do.
- The documentation site has a changelog page, made from this file.
- Documentation site: the API overview downloads the Postman collection and code blocks look like the sign-in screen's
  terminal, with syntax colors. The sign-in screen links to the documentation.
- **Documentation site: an "Architecture" section** (before "Server"), an engineering reference for who wants to understand, self-host, fork or contribute, naming files and functions: components, repository, layers, request lifecycle, authentication and authorization, the data model (one page per schema, with ER diagrams, every table and column, constraints, indexes, lifecycle and Redis keys), memory retrieval and the Context Engine, documents, the flow engine, the MCP server, command line and clients, portal, gateway, configuration, tests, releases and contributing. In English and Spanish, with Mermaid diagrams (loaded only on pages that have one, light and dark, zoom and drag). A test compares the data model pages with the schema built from the migrations. The architecture, gateway, testing and extending pages moved there from "Server"; their old addresses redirect.
- **API reference in the documentation site (`/docs/api`), replacing Swagger UI.** An overview and one page per endpoint of the four services, grouped by service and resource in the sidebar, each in its own tab and address, found with `Ctrl+K` by path, method or summary. Parameters and body fields in tables, responses with an example, and a **Try it** side panel: token kept in memory only, confirmation before deleting or cutting something off, copy as cURL, file downloads. In English and Spanish.
- Every endpoint, parameter and request field of the four APIs has a summary and description, and endpoints are tagged by resource (no behaviour or schema change; the Postman collection carries them).
- **A public documentation site at `/docs`** (no sign-in), part of the portal build: Getting started, Concepts, Web portal, Agents (MCP), CLI and Server, with sections and pages in the sidebar, pages in tabs, search over titles, headings and text (`Ctrl+K`), an "On this page" side panel, previous and next links and copy buttons on code.
- **Groups can let `user`-level members read what others created** in the categories (documents, flows) or contexts (memory) the group names one by one: get, list, search, versions, diagrams, runs and counts. Changing, deleting, archiving and running still need ownership (`403`). A module granted whole gives nothing. The `auth_set_group_scopes`, `auth_add_group_member` and `auth_create_token` descriptions and the skill (`references/auth.md`) say so.
- **The documentation is in English and Spanish**, following the portal's language preference (including "system"). Switching is live and keeps the tab, the address and the section being read; anchors are the same in both languages, and only the language in use is downloaded. Pages live in `packages/cerebro-portal/content/docs/<en|es>/`, and a test fails when a page is missing, the headings differ, or an internal link or anchor is broken.
- Documentation site: "Previous" and "Next" keep the current tab (the new page takes its place, or the tab closes if the page is already open in another one), with back, forward and reload following along.
- **Gateway: `/docs` is now shared between that site and the old unprefixed alias of the docs API.** Only the API's own paths (`/docs/health`, `stats`, `size`, `activity`, `categories*`, `documents*`, `openapi.json`) still reach `cerebro-docs-api`; everything else under `/docs` is served by the portal. Existing CLIs and scripts keep working; `/docs/docs` and `/docs/redoc` are no longer forwarded (use `/api/`). Deploying needs the gateway and the portal updated together.
- The portal search (Ctrl+K) offers actions besides screens: create records, contexts, documents, flows, categories, users, groups and tokens, download a backup, change the password, theme, language and sign out. Only what the session may do is listed.
- **Portal: "My account", for every user** (`/account`, from the account menu). Profile (username, editable email, level, groups, member since), password change (it closes every session and returns to sign-in), the live sessions and connections with where each comes from, one per row, with close and "close the other sessions", and the theme and language choices. The account menu shows the email next to the level. The master user sees it too, without email or password editing.
- **Auth: self-service endpoints** `GET /me`, `PATCH /me` (email, unique ignoring case), `GET /me/sessions`, `DELETE /me/sessions/{id}` and `DELETE /me/sessions`, strictly limited to the caller's own identity. Changes need a session token (password or OAuth login), not an API token. Closing a connector also revokes its refresh token. `cerebro-clients` gained `me`, `update_me`, `my_sessions`, `close_session` and `close_other_sessions`; no MCP tool. Migration `007_session_origin.sql` records where a session comes from (`portal`, `cli`, `mcp`; older ones are unknown); `POST /login/password` takes `origin`.
- **Portal: Administration redesigned, with five screens, Users, Groups, Tokens, Logs and Backup.** Users (`/admin`) and Tokens (`/admin/tokens`) are edge-to-edge tables with search, filters and resizable and reorderable columns, one datum per column, and create and edit in a side panel; email, level and groups of a user are saved together. Groups has its own screen (`/admin/groups`; `/admin?tab=groups` redirects), as cards or a table, and its members and scopes can be set while creating it. Tokens keep the active switch in the row and revoke from the panel. Logs is a full-width console and Backup a plain page.
- **Portal: Flows redesigned, with three screens, Categories, Flows and Runs.** Categories (`/workflows/categories`) shows them as cards or as a table with their flow counts and search, and creates, edits and deletes them in a side panel; it replaces "Manage categories". Flows (`/workflows`) is a table with search, a category filter, sorting, paging and resizable and reorderable columns; "New flow" opens in a side panel. A flow now opens in its own tab, named after it, with the diagram or the YAML, its steps, details, referenced documents (which open in their own tab), previous versions and deletion in a sidebar; closing it or leaving with unsaved changes asks first. Runs (`/workflows/runs`) is a table with category, status and awaiting-approval filters, a search box and a read-only side panel with the facts and the timeline. `/workflows?tab=runs` redirects to the new address and other links keep working. Archiving a category is shown as "Coming soon": the API does not have it yet.
- **Flows: `GET /runs` takes `q`**, a case and accent insensitive search over the flow code, the flow name and the run id, within what the caller can already see; `cerebro-clients` gained `browse_runs` for it. Migration `006_unaccent.sql` enables the PostgreSQL `unaccent` extension.
- **Portal: Documents redesigned, with two screens, Categories and Documents.** The sidebar has a new **Documents** category, and Flows is now a category of its own; **Knowledge** is gone. Categories (`/documents/categories`) shows them as cards or as a table with their document counts, relative size and last update, with search and a visibility filter, and creates, edits and deletes them in a side panel; it replaces "Manage categories". Documents (`/documents`, as before) keeps search, the category and status filters, sorting and paging in an edge-to-edge table with resizable and reorderable columns; "New document" (writing, file import and new category) opens in a side panel. A document now opens in its own tab, named after it, with its contents and the current section, its details, previous versions and deletion in a sidebar; it is edited in that tab, and closing it, leaving or signing out with unsaved changes asks first. Existing document links keep working. Archiving a category is shown as "Coming soon": the API does not have it yet.
- **Portal: the details of a memory are plain label and value rows**, not inner cards.
- **Portal: a Memory section with two screens, Contexts and Records.** The sidebar has a new **Memory** category. Contexts (`/contexts`) shows them as cards or as a table, with their memory counts and relative size, search and a filter by kind, and edits them in a side panel; it replaces "Manage contexts". Records (`/memories`, as before) keeps search, filters, sorting and paging in an edge-to-edge table with sort icons, and reads, creates and edits memories in a side panel that leaves the list usable (it covers the page on small screens). The context filter is now part of the address. Unsaved forms survive switching tabs, and discarding them, reloading or signing out asks first. Archiving a context is shown as "Coming soon": the API does not have it yet. Both tables let you resize columns (double click resets one) and drag them into another order, remembered per browser, with "Reset columns" to undo it. Records now starts ordered by last update, newest first (it was creation date), and its header shows it.
- **Portal: tabs, search and a new top bar.** The portal now runs inside Tabdeck UI's shell: every screen opens in a tab (once each), `Ctrl+K` / `⌘K` finds any screen, and the theme and language choices (light, dark or system; English, Spanish or system) are buttons in the top bar. The sidebar groups the screens under Memory, Documents, Flows and Administration. Addresses, back/forward and reload work as before; open tabs and sidebar sizes are remembered per user in the browser.
- **Portal: the username field is focused when the sign-in screen loads** (the password field after a rejected attempt).
- **Portal: "System" option for theme and language, and now the default.** The theme follows the operating system and the language follows the browser (Spanish for Spanish, English for anything else), both changing live while the portal is open. The sign-in screen has both selectors (light/dark/system and EN/ES/system). The controls inside the portal offer the same choices. Everybody starts on System, returning users included: earlier versions saved the detected language and theme as if they had been chosen, so those values are no longer read and are removed. Choices made from now on are kept. The theme is applied before the app loads, so there is no flash of the wrong one.
- **Portal: the sign-in screen shows the cerebro version**, linked to its release. It comes from the version in the portal's `package.json`, and a test keeps it equal to the newest release in this file.
- **Portal: Tabdeck UI added as a dependency**, as a built package committed in `packages/cerebro-portal/vendor/`, until the library is published to npm. It draws the shell, the Overview, the Memory, Documents, Flows and Administration screens.

### Changed
- Portal: a new document can be continued in a tab of its own ("Open in a tab" above the text); the side panel stays for quick ones. Drop-down text is centred.
- Portal: tabs can be dragged and closed all at once, closing one returns to the previous one, drop-downs follow the theme, edit forms no longer take the focus, descriptions are taller and groups can be chosen when creating a user.
- The account menu of the portal shows the email and level, and leads to My account, the password and the open sessions.
- Portal tables hold one value per column: names, identifiers, descriptions, content and run ids that were stacked in one cell are now separate columns, and the status of records and documents is a column when the list mixes states.
- **Portal: the Overview is the Home tab, redesigned.** Figures with links to each module, the activity calendar with its module filter and a period selector (replacing the Years card), and line/donut chart cards, all with animated entrances (not with reduced motion). Block handles show only after "Reorder blocks"; the saved order is kept. The sidebar no longer has an Overview entry.
- **Portal: the address of a module the account cannot use now goes to the Overview** instead of showing the screen with errors.
- **Portal: IBM Plex is the font of every screen.**
- **Portal: theme changes cross-fade** (about 250 ms) instead of snapping, from the selectors or the system. Not under "reduce motion".
- **Portal: new sign-in screen.** A header with the theme and language selectors (icons and flags), a form card with a show/hide password button, a hero with a terminal for the Windows CLI, the Linux CLI and MCP (with the address of the instance), three cards for memory, documents and flows, and the credits. From about 1280x720 up it is one 1600x900 composition scaled to the window and centred, so it keeps the same proportions on any screen; smaller windows and phones get a fluid layout. The "Could not reach the server" message is now translated. It uses the IBM Plex fonts, bundled with the portal (`@fontsource`, no external requests).

### Fixed
- **A `user`-level account signing in with a password got `403` in Documents and Flows.** A token of a person that names no modules now reaches every module, limited to what they created. This also applies to API tokens created for a `user` without modules. Service tokens are unchanged.
- **Tokens of a deactivated user kept working in Memory and Documents.** Every service now refuses them.
- Documents: moving or renaming a document no longer takes over the old-address redirect of someone else's document.
- CLI: `cerebro restore` stops at the first SQL error, runs in one transaction and reports the failure, instead of saying it completed.
- CLI: removed `cerebro memory token create|list|revoke`, which called functions that no longer exist; use `cerebro token`.
- Portal: the texts about who can delete categories and records now match what the API enforces.
- **Auth: a password change now deletes the user's OAuth refresh tokens and pending authorization codes** (security). Connectors authorized before migration `005` kept a working refresh token after it.
- **Auth: refreshing an OAuth token ends the previous access token** (change in behavior), so one connection has one live session.
- **Auth: `current_password` is checked whenever a user sends it for their own account**, admins included; it used to be ignored for them.
- **Portal: "Clear filters" and "Reset columns" no longer push the filters around when they appear.** Both are in the header of every list, next to its main button.
- **Portal: double click (or `Enter`) on the separator of a right side panel restores its width**, in the Memory, Documents and administration screens and in an open document.
- **Portal: clicking the open row or card again closes its side panel**, in Records, Contexts and Categories. Unsaved changes are still asked about first.
- **Portal: the categories in the sidebar no longer scroll when they fit.** The block is as tall as its categories, up to half of the sidebar, by default and after double click (or `Enter`) on its separator; it was a fixed height.
- **Portal: hidden document categories can be seen, edited and shown again.** They disappeared from Categories once hidden, so there was no way back. `GET /categories` in cerebro-docs takes `include_hidden=true` (default `false`, so MCP, the CLI, `cerebro-clients` and agents get the same list as before; the category scope still applies), which the Categories screen uses. Pickers and filters keep leaving them out, except the category the list is already filtered by.
- **Portal: the side bar of an open document can be widened**, like the other side panels (same handle, keys, limits and remembered width), and it goes below the text at the same window size. A long table of contents scrolls on its own, so the details stay in sight.
- **Portal: the document search finds fragments of words.** `GET /documents/browse` (used only by the portal) now also matches what you type inside a word, in the title or the content, ignoring case and accents: `mi` finds *terminal*. Matches in the title come first. The search used by agents and the CLI does not change.

### Removed
- **Swagger UI is gone**: `/api` and `/api/` redirect to `/docs/api`, and `gateway/apidocs` with its compose mount was removed. Deploying needs the gateway and the portal updated together.

## [3.1.1] - 2026-12-30

### Security
- **Flow text is shown literally in diagrams.** Step ids, descriptions, branch conditions, tools and group names can no longer add HTML, images, styles or Mermaid directives to a diagram, and the portal only allows text formatting in diagram labels.
- **Only a portal sign-in can confirm an MCP connection (change in behavior).** The OAuth sign-in page no longer accepts CLI, connector (MCP) or API session tokens for "Confirm connection". Sessions now record where they were opened (`origin`; migration `007_session_origin.sql`, applied on startup by `cerebro-auth`). `POST /login/password` takes an optional `origin` (`portal` or `cli`). Portal sessions opened before the upgrade are not recognised: the page asks for username and password once.
- **A token's own context and category restriction always applies (change in behavior).** It was ignored by `cerebro-memory` when a group granted the whole module, and a `null` list widened the group's list in `cerebro-docs`. Tokens affected lose access they should not have had.
- **Editing memory metadata no longer holds two database connections at once**, which could leave `cerebro-memory` unresponsive under concurrent edits.
- **Flow YAML is bounded (change in behavior).** `POST /flows/validate`, `POST /flows` and `PATCH /flows/{code}` reject anchors and aliases, more than 256 KB and more than 64 levels of nesting. Flows already stored stay readable and runnable, but must drop anchors to be saved again.
- **Memories and documents have size limits (change in behavior).** A memory takes up to 20,000 characters of content and a document up to 1,000,000, both with titles up to 500, checked on create, update and section patch (the resulting document). Stored rows over a limit stay readable.
- **Large or repetitive text no longer stalls a service**: the connection-string credential filter and the document section parser now run in linear time. The filter also flags a `://user:password@host` whose scheme does not start with a letter.

## [3.1.0] - Smaller agent responses, ownership fixes, non-expiring CLI and connector logins

### Security
- **A context or category is modified only by the user who created it, or an admin (change in behavior).** Memory contexts, document categories and flow categories record their creator; `PATCH /contexts/{slug}` and both `PATCH /categories/{slug}` answer `403` to anyone else who can see them, group mates with `owner` access included. Adding memories, documents or flows to them is unchanged, and so is deleting. **The ones that already exist have no creator, so after the upgrade only admin/root can edit them.** A token with no user creates them without creator too. The skill is updated; the claude.ai copy needs a manual re-upload.
- **Learned context preferences and disambiguations now belong to a user (change in behavior).** They follow the ownership rule of memories: automatic scoping, `GET /stats` (counts and `preferences_learned`), `POST /disambiguations/{id}/resolve` (someone else's is a `404`) and the export only see the caller's own (their groups', for `owner`; everything, for admin/root). Each user's weights are separate; a caller who sees several gets their sum. **What was learned before the upgrade has no owner and only helps admin/root**, so other users start learning from zero. Migrations: memory `007_creators_and_learning_owners.sql`, docs and flows `005_category_creator.sql`, applied on startup.
- **Ownership is now enforced on by-id routes, not only on listings (change in behavior).** A `user` or `owner` token could act on resources of other people if it knew their id and could see their context or category. In cerebro-docs: read a document's version history, replace it, patch a section, archive, unarchive and delete it. In cerebro-memory: create a link from or to someone else's memory, and remove such links. `GET /stats` also counted other people's memories, documents, versions, flows and runs. All of these now apply the ownership gate. A resource you do not own answers exactly like one that does not exist (404), including where memory used to answer `403 ... does not own memory`, and where flows and runs answered a category 403 that revealed they existed. Admin, root and group access (`owner`) are unchanged.

### Added
- **Search evaluation for cerebro-docs** (`packages/cerebro-docs/evals/`): an invented corpus and 62 queries, run against a throwaway Postgres with `evals/run.sh`. Not part of the test suite.
- **See how big stored content is before loading it.** `GET /size` on cerebro-memory (`context?`), cerebro-docs and cerebro-flows (`category?`, `top?`, default 10, max 50) reports characters, computed in SQL: per context the active memories and their characters plus the archived/superseded characters; per category the active and archived documents and their version history, or the flows' current and older YAML; with totals, and the largest documents/flows. It counts only what the caller can read in the listings (context/category scope, ownership, hidden categories left out unless named). Exposed as one MCP tool, `content_size(module?, scope?, top?)` (the skill is updated; the claude.ai copy needs a manual re-upload), `cerebro size [--module] [--scope] [--top]` in the CLI, and `size()` in `cerebro-clients`.
- **Read part of a document.** `GET /documents/{category}/{slug}` takes `view=outline` (no `content`: `size_chars`, `preamble_chars` and the headings with the size of each section) or `section=<heading>` (only that section; 404/409 listing the headings when it is missing or duplicated). `GET /documents/{id}/versions` takes `view=summary` (`size_chars` instead of `content`) and `version=N`. Defaults are unchanged; `cerebro-clients` takes the same arguments.
- **`view=full|summary` on the listings** (`GET /documents`, `GET /documents/archived`, `GET /flows`; default `full`, so the portal, CLI and existing callers are unaffected). `summary` omits `content`/`yaml_content` and adds `size_chars`; documents also get `excerpt` (first 240 characters, or plain-text fragments around the match when `q` is given). `cerebro-clients` list methods take `view`.
- **`scripts/measure_responses.py`** reports the size of what a model receives from `/mcp`: the tool list and the answer of each read tool, with the heaviest fields. It only calls read tools; run it against a test instance, since memory searches can teach the Context Engine a preference.
- **Portal: export a flow diagram as Mermaid source.** The diagram's Export menu gains "Mermaid source (.mmd)" next to PNG, SVG and PDF, so the flow can be opened in mermaid.live, GitHub or Notion, or edited by hand.

### Changed
- **Document search finds much more (change in behavior).** `q` on `GET /documents` and `/documents/browse` (so `docs_search`, `cerebro docs search` and the portal) now ignores accents and Spanish plurals and inflections, and when no document has every word it returns those with at least half of the meaningful ones. Quotes, `-word` and `or` work as before and are never relaxed; quoted phrases now also ignore accents and inflections. A query made only of Spanish stopwords returns nothing. On the evaluation set, hit@1 goes from 0.38 to 0.92 with no false positives. Migration `004_search.sql` runs on startup: it installs the `unaccent` extension and reindexes existing documents. The skill is updated; the claude.ai copy needs a manual re-upload.
- **The MCP server sends a model much less (change in behavior).** The APIs, clients, CLI and portal are unchanged. Tool descriptions are cut from about 45,000 to 18,000 characters and the tools no longer declare an `outputSchema` or return `structuredContent` (the text content is the same data), which halves `tools/list` (about 67,000 to 34,000 characters). `memory_search`, `memory_related` and `memory_timeline` return compact memories: no empty fields, `source`, `updated_at` or `edge_id`; `status` and `confidence` only when not the default; a single date. An ambiguous `memory_search` states each thing once: `message` only says how to resolve it, `scope_decision` carries `candidates` and `results_by_candidate` (content cut to 200 characters), and `disambiguation_id` is no longer returned. `note` is only present when there is one. The skill is updated; the claude.ai copy needs a manual re-upload.
- **MCP tools no longer return bodies nobody asked for (change in behavior).** `docs_list`, `docs_search`, `docs_list_archived` and `flow_list` return summaries (`size_chars`, plus `excerpt` for documents); `docs_save`, `docs_update`, `docs_patch_section`, `docs_archive`, `docs_unarchive`, `flow_save` and `flow_update` answer with `size_chars` instead of `content`/`yaml_content`. Use `docs_get`/`flow_get` for full content. The skill is updated; the claude.ai copy needs a manual re-upload.
- **`docs_get` and `docs_history` no longer load whole bodies by default (change in behavior).** `docs_get` answers a document over 12,000 characters that has headings with its outline; pass `section=<heading>` or `full=True` (needed before `docs_update`). `docs_history` lists versions without `content`; pass `version` to read one. The skill is updated; the claude.ai copy needs a manual re-upload.
- **The README is now a short introduction.** What it is, what is in the box, how to run it and where to read more. The detailed sections moved verbatim to `docs/reference/` (getting started, architecture, memory service, docs and flows, security, MCP, CLI, testing), indexed in `docs/README.md`. The `flow_diagram` guidance in the skill is expanded.
- **The skill documents every MCP tool, and `CLAUDE.md` now requires it.** `skills/cerebro` gains `memory_update_context` and `memory_delete_context`; the rule "the skill must follow the MCP tools" joins the expected workflow. The claude.ai copy of the skill needs a manual re-upload.
- **CLI and MCP logins no longer expire.** `cerebro login --user` now mints a session with no expiry (`POST /login/password` accepts `remember: true`, and `expires_at` comes back `null`), and the stdio MCP server reuses it. OAuth refresh tokens of MCP connectors have no expiry either (`OAUTH_REFRESH_DAYS` is gone; migration `006_non_expiring_sessions.sql` also lifts it from live connections). The portal keeps its 12 h session. They end only when revoked: logout, password change, token revoked or disabled, user disabled. Changing the master `ADMIN_PASSWORD` in `.env` does not end them. After upgrading, run `cerebro login` once with the new CLI.
- **Portal dashboard: the evolution lines follow the year picker.** Choosing a year next to the activity heatmap now also redraws the three line charts for January to December of that year (up to the current month for the current year); "Last 12 months" keeps the rolling window. The pie charts are unchanged, since they show what exists now.

### Fixed
- **Headings inside fenced code blocks are no longer treated as headings.** A `# comment` in a shell block could cut a section short in `docs_patch_section`, or be patched as if it were a section.
- **Portal: the current page is now marked when the sidebar is collapsed.** In the icon rail every icon looked the same, so there was no way to tell which menu was active. The active icon now gets a tinted tile with a blue ring, in light and dark themes.

## [3.0.0] - Phase 1C: web portal, OAuth for connectors

### Added
- **Connector sign-in for `/mcp` (OAuth 2.1).** Clients that cannot set a header (claude.ai, ChatGPT, Cursor and any other MCP client) now add the bare URL and are taken to a cerebro sign-in page; after you confirm, the client registers and renews the token by itself. `cerebro-auth` gains an authorization server (authorization code + PKCE S256, public clients, dynamic registration open to any provider, with https / loopback / app-scheme redirects only and an optional `OAUTH_REDIRECT_ALLOWLIST`; loopback redirects ignore the port), migration `004_oauth.sql` (`oauth_clients`, `oauth_codes`, `oauth_refresh_tokens`; codes and refresh tokens hashed), discovery documents at `/.well-known/oauth-protected-resource[/mcp]` and `/.well-known/oauth-authorization-server` (gateway route `handle /.well-known/oauth-*`) and `GET/POST /api/auth/oauth/authorize`, `POST /oauth/register`, `POST /oauth/token` (not in the OpenAPI/Postman: they are protocol endpoints). The access token is an ordinary 12 h session token; the refresh token lasts 90 days (`OAUTH_REFRESH_DAYS`) and is rotated on use, and a refresh re-checks that the user is still active and that the session token it was issued with was not revoked or disabled (migration `005_oauth_refresh_session.sql`), so ending the connection from the portal is immediate. Registration is bounded: clients that never completed a sign-in are purged after a day and at most 1000 are kept (`503` beyond that). The sign-in page is a small centred card in the portal's palette (light/dark); when the portal session is live in the same browser it shows the user with a **Confirm connection** button (and "Use another account"), otherwise username + password with the usual lockout. `/mcp` now answers `401` with `WWW-Authenticate: Bearer resource_metadata=...` and also turns an expired or revoked token into an HTTP 401 (validated against `cerebro-auth`, cached 30 s) so connectors use their refresh token. The header bearer token keeps working. New `CEREBRO_PUBLIC_URL` (`.env`) names the public address used in the metadata (empty = forwarded headers). `passwords.password_login` is split into `authenticate_password` + `mint_session`, no behaviour change.
- Flow diagrams: `GET /flows/{code}/diagram?format=mermaid&version=` in `cerebro-flows` (deterministic Mermaid from the complete definition: tasks, decisions with labelled branches, delegates with `parallel_group` boxed, terminals, approval checkpoints with a dotted rejection edge), `FlowsClient.get_flow_diagram`, MCP tool `flow_diagram` (45 tools) and `cerebro flow diagram <code> [--version N]`.
- Portal Flows screen with two tabs. **Flows**: searchable, sortable, paginated table of definitions; a side panel with the definition switchable between YAML (copy/download) and a flowchart diagram (also per saved version) with pan and zoom controls (drag, wheel, +/- buttons, fit, 100%, keyboard, full screen) for large flows, export to PNG, SVG or PDF (always light on white; PDF is a one-page raster image), and copy of the Mermaid source, the cerebro documents the flow references (metadata references and delegate prompts, opening in a nested document panel), version history, YAML editing with a Validate button, and delete; a "New flow" panel with a starter template, inline category creation and single-file `.yaml`/`.yml` upload (also available when editing). **Runs**: table filtered by status, category and "only awaiting approval", with a badge on the tab counting runs stopped at a checkpoint; a side panel with the current step, the run's timeline (audit trail). The Runs tab is read-only: approving, rejecting or aborting stays with the agent (MCP/CLI). New `cerebro-flows` endpoints `GET /flows/{code}/references`, `GET /flows/browse`, `GET /flows/{code}/versions`, `GET /runs` (adds each in-progress run's live position from Redis: current step, `awaiting_approval`, and `expired` when its pointer is gone) and `GET /runs/{run_id}/events`; portal-only, so deliberately no client/MCP/CLI mirror.
- Portal flow-category management: a "Manage categories" side panel on the Flows tab to list (with each category's flow count), create, rename/re-describe and delete categories; deleting one that still holds flows asks for confirmation and removes them with their versions and runs. The slug and code prefix stay immutable. New `cerebro-flows` endpoints `PATCH /categories/{slug}` (name, description; `write` scope) and `DELETE /categories/{slug}?force=` (`admin` scope; 409 while it has flows unless forced); portal-only, no client/MCP/CLI mirror. The flow definition view now opens on the diagram by default and its toolbar shares one row with the view tabs.
- Postman collection `docs/postman/cerebro.postman_collection.json` (84 requests: Memory, Documents, Flows, Auth), **generated** from the four services' OpenAPI documents by `scripts/generate_postman.py` so it cannot drift: `{{baseUrl}}` is the gateway, every request goes to `/api/<service>`, collection-level Bearer `{{token}}`, JSON body examples built from the schemas, and "Sign in with password" stores the session token. CI fails (`--check`) when it is stale, and `CLAUDE.md` now requires regenerating it on any endpoint or contract change. There was no collection before.
- Gateway: canonical **`/api/<service>`** prefix (`/api/memory`, `/api/docs`, `/api/flows`, `/api/auth`); the old unprefixed `/memory` etc. stay as **aliases** of the same backends, so existing deployments, scripts and saved logins keep working. **`/api/` serves the API documentation**: one page with a how-to (base URL, bearer token, a sign-in box that fetches a session token, `curl`), the MCP connection example and a Swagger UI tab per service (each service's own `openapi.json`, `servers` rewritten to `/api/<service>`, token box for Try it out). Swagger UI 5.17.14 is vendored in `gateway/apidocs/vendor/` (no internet needed at runtime, Apache-2.0).
- **MCP over HTTP at `/mcp`**: new `cerebro-mcp` container (`python -m cerebro_mcp.http`, `cerebro-mcp-http` entry point; image built from the repo root) behind the gateway. Same tools as stdio, streamable HTTP, **stateless**, and **the token comes on every request** (`Authorization: Bearer`): it is forwarded to the APIs, so each caller does exactly what their token allows; a request without one gets 401 and the environment token is ignored in this mode. The `memory_search` pending-disambiguation slot is now keyed by caller. `cerebro-mcp` now requires `mcp>=1.10`.
- Clients/CLI/portal moved to the new routes: `cerebro_clients.config` derives `<gateway>/api/<module>` from the saved login, `cerebro login --url` talks to `/api/auth`, the portal's API client prefixes `/api` in one place (`apiUrl`) and its dev proxy forwards `/api` and `/mcp`. **Upgrade note**: a CLI saved against a gateway that predates `/api` needs the server upgraded (or `CEREBRO_*_URL` set to the old `/<module>` URLs, which still work).
- Docs: the web portal in the user manual (new section 7: sign-in, the screens, the administration group; later sections renumbered), the README (portal section, developing it, quickstart) and DEPLOY (opening it, portal-based token management, master user in the security checklist).
- CI: a `portal` job in `.github/workflows/tests.yml` (parallel to the Python suites, no database): `pnpm install --frozen-lockfile`, `tsc`, `vitest` (including the en/es translation parity test) and `vite build`. It fetches Ixchel over anonymous https with the same git rewrite as the portal's Dockerfile. Nothing is published from it.
- Portal session expiry: when a session ends on its own (it reaches `expires_at`, any request answers 401, or it is closed in another tab) the portal returns to the sign-in screen with a "your session has ended" notice instead of dropping silently, and signing back in lands on the page the person was on. Explicit sign-out shows no notice; tabs stay in sync through the `storage` event. No API change.
- Master user from `.env`: `ADMIN_USER` / `ADMIN_PASSWORD`. Defined by the deployment and checked against the environment on every password login (like the root token), never stored in the database, so editing `.env` and restarting `cerebro-auth` rotates it. It gets a regular `admin` session token (no user row; modules memory/docs/flows) and can log out like any session. Unset, half-set or shorter-than-10-character values disable it; a database user cannot be created with its name (409); repeated wrong passwords lock it with `429` (in-memory counter per process). Fixes the zero-state of a fresh deployment, where only the root token existed and nobody could sign in to the portal without first using the CLI. No API change.
- Portal **Backup** screen (admin only, `/admin/backup`): one button that downloads a full `pg_dump` of the instance through the existing `POST /auth/backup`, with notes that the file holds token and password hashes, that there is no restore from the portal, and that the dump is buffered in the browser (very large instances should use `cerebro backup`). No API change.
- Portal **Logs** screen (admin only, `/admin/logs`): one tab per module that records logs today (Memory → `audit_log`, Flows → run events), each shown as raw text, one line per record (`timestamp key=value … {json}`), newest first, with a line filter, a Live toggle (5 s), Refresh, Load older, copy and download as `.log`. Sources are a data-driven list (`lib/logs.ts`), so a new tab appears when a module gains log coverage; docs (only `document_versions`) and auth record no logs yet. New admin-only `GET /logs` in `cerebro-memory` (keyset by `id`; filters `agent`, `action`) and `cerebro-flows` (keyset by new `seq`; filters `flow`, `event_type`), both `{items, next}`; flows migration `004_run_event_seq.sql` adds `flow_run_events.seq` because events written in one transaction share `created_at`. Portal-only, no client/MCP/CLI mirror.
- Portal: referenced documents that do not exist yet show an **Upload** button in a flow's "Related documents". It opens a panel fixed to the `cerebro-docs://category/slug` target (title + Markdown, or a dropped `.md`/`.txt`), creating the category as hidden when missing, since those categories never appear on the Documents screen. No API change.
- Portal administration. **Users & access** (`/admin`): users (search, active/inactive filter; create with optional password; edit email and access level; add/remove from groups; reset password, which closes their sessions; deactivate/reactivate) and groups (create, rename, members, the modules each grants with optional per-context/category limits, delete). **API tokens** (`/admin/tokens`): list with owner, permissions and modules, create for a user or as a service token with the secret shown once, revoke; password-login session tokens are hidden unless asked for. New `cerebro-auth` endpoints, all admin-only and portal-only: `PATCH /users/{name}` (refuses to demote or deactivate the last active admin), `GET /groups`, `PATCH`/`DELETE /groups/{slug}`, `DELETE /groups/{slug}/members/{user}`; `GET /users` now lists each user's groups.
- Portal API tokens can be switched **off and on** with a toggle, which is different from **revoking** (permanent, practically a delete, with its own confirmation). Off is a new reversible `disabled_at` column on `cerebro_auth.api_tokens` (migration `003_token_disabled.sql`); memory, docs, flows and auth all reject a token while it is set (`AND disabled_at IS NULL`, as for `revoked_at`), and clearing it restores the same secret. New admin-only, portal-only `PATCH /tokens/{id}` (`{active}`; 409 on a revoked token); `GET /tokens` returns `disabled_at`; `DELETE /tokens/{name}` is unchanged. The token list shows On / Off / Revoked and defaults to "All". The scope editor no longer uses a nested scrolling list and the admin panels reserve their scrollbar gutter, to stop the content from jittering as the pointer moves over them.
- Portal dark mode: softer foreground (`#cdd6e2`, ~11:1 instead of ~17:1 near-white), which also tones down the primary buttons and the active tab.
- **Fix:** deleting a docs category, a flows category or a memory context returned 403 for a user whose access level is `admin`, because those endpoints required the `admin` *scope*, which only the root token carries (user and session tokens have `read`/`write`). They now accept the `admin` scope **or** the `admin` access level (`require_admin` in each service). `owner` and `user` levels are still refused.
- Portal Documents screen: table with category and status filters, sortable columns, full-text search, a persisted rows-per-page selector and a pagination bar that stays in place; a resizable side panel that renders the document's Markdown (GFM tables, code, links) with its version history, inline editing with a Write/Preview switch (including moving it to another category), archive/restore and delete; a "New document" panel; and a categories panel to create, rename, hide and delete categories. New `cerebro-docs` endpoint `GET /documents/browse` (paginated, sortable, `status` active|archived|all, full-text `q`, returns an excerpt and a `total`, same category/ownership gates as `GET /documents`); it is consumed by the portal only, so there is deliberately no client/MCP/CLI mirror.
- Portal document viewer: Preview / raw Markdown switch and a copy-to-clipboard button and a download-as-`.md` button (also in the editor; works over plain http via an `execCommand` fallback); in-document `#anchor` links and footnote links now scroll to their heading inside the panel instead of opening a new tab (headings get GitHub-style ids).
- Portal "New document" panel: drag-and-drop (or click) upload of `.md`/`.txt` files. One file fills the form so it can be reviewed first; several files open an import list (title from the first `# heading`, identifier from the file name, same rule as `cerebro docs import-markdown`) with a choice to skip or update documents whose identifier already exists, and a per-file result summary. Successive drops accumulate into the same selection, each entry can be removed, and going back to a single file returns to the regular form. Done client-side with the existing `POST/PATCH /documents` calls, since there is no bulk endpoint.
- Portal Memory screen: paginated list with context/type/status filters and sortable columns, semantic search, and a detail panel with metadata and related memories (deep-linkable with `?id=`). New `cerebro-memory` endpoints `GET /memories` (paginated browse: `context`, `type`, `status`, `sort`, `order`, `limit`, `offset`; returns `items` and `total`) and `GET /memories/{id}`, both honoring the context scope and the ownership gate. They are consumed by the portal only, so there is deliberately no client/MCP/CLI mirror (MCP already has search and timeline).
- Portal Memory screen, second pass: roomier filter card with labeled controls and a clear-filters button, every column sortable (the `GET /memories` `sort` now also accepts `title`, `type` and `context`), a persisted rows-per-page selector with a range indicator, "New memory" and "New context" dialogs (permission errors from the API are shown as messages), and a redesigned detail panel with inline content editing (stored as a new version), Forget with confirmation, and a width the user resizes by dragging its left edge (remembered, keyboard accessible).
- `cerebro-memory`: `PATCH /memories/{id}` now accepts `title`, `type`, `importance`, `confidence` and `occurred_at` besides `content` (all optional, at least one required). A new `content` still stores a new version; metadata-only edits are made in place so an importance tweak does not fill the history with superseded rows. New `PATCH /contexts/{slug}` edits `name`, `kind` and `description` (the slug is immutable because token and group scopes reference it). Mirrored in `MemoryClient.update_memory`/`update_context`, MCP (`memory_update` extended; new `memory_update_context` and `memory_delete_context`, 46 tools in total) and the CLI (`cerebro memory update`, `cerebro memory context list|create|update|delete`).
- Portal: slim scrollbars in the theme colors (Ixchel hides every scrollbar by default; the sidebar keeps its own rule and stays hidden).
- Portal Memory screen: the detail panel edits title, type, importance and date as well as the content (edit mode shows only the form, with nothing repeated), and a "Manage contexts" panel creates, renames, re-describes and deletes contexts (deleting is admin-only on the API; the confirmation states how many memories go with it). "New memory" and context management open in the same resizable side panel as the detail view instead of modals, sharing one remembered width. Paging keeps the pagination bar in place (the table holds its height and previous rows stay visible while the next page loads), so it can be clicked repeatedly.
- Portal overview: the activity heatmap now fills the card width, labels weekdays and has a GitHub-style year selector (last 12 months plus every year with data); the three dashboard blocks (cards, activity, charts) can be reordered by drag and drop (pointer or keyboard) and the order is saved per user in the browser, with a "restore default layout" link. `GET /activity` of memory, docs and flows accepts `year` (calendar year, overrides `days`) and returns `years` (years with visible activity).
- Portal credits line (creator, MIT license, GitHub) on every screen: prominent in the login panel, discreet inside the portal.
- Portal login: split layout with a side panel (tagline, copy-ready CLI install and login commands built from the URL the portal is served on, and the creator/MIT license credit).
- Portal overview: three charts (memories, documents, flows) under the activity heatmap, each switchable between a line (created/updated per month over the last year) and a pie (memories per context, documents per category, flows per category; the 5 biggest slices plus "Other"). `GET /stats` of `cerebro-docs` and `cerebro-flows` gained `documents_by_category` / `flows_by_category` (honoring category scope and the ownership gate); existing fields are unchanged.
- Portal i18n (English/Spanish) with `i18next`: language switcher in the top-right corner of every screen, including the login; the choice is persisted in `localStorage` (`cerebro.lang`) and defaults to the browser language. The login is a custom form because Ixchel's `LoginScreen` ships fixed Spanish copy.
- `cerebro-portal`: a React + Vite + TypeScript + Tailwind web portal (Ixchel
  components) served by its own nginx container behind the gateway, which now routes
  everything that is not an API prefix to it. First screens: username/password login
  (same session tokens as the CLI) and an overview with clickable module cards and a
  GitHub-style activity heatmap. Client-side routes are `/memories`, `/documents`,
  `/workflows` and `/admin` so they never collide with the API prefixes.
- `GET /activity?days=N` in `cerebro-memory`, `cerebro-docs` and `cerebro-flows`:
  per-day counts (created / updated; for flows, definitions created / runs started),
  honoring the token's scope and the ownership gate. Feeds the heatmap.
- `scripts/seed_demo.py`: fills a **disposable** instance with simulated users,
  contexts, memories, documents and flows, backdated over ~6 months.
- `CEREBRO_GATEWAY_BIND` in `compose.yaml` (default `127.0.0.1`) to expose the gateway
  on the LAN of a throwaway test server.

### Fixed

- Portal: the context type filter found nothing for types written in Spanish. It now offers the types that exist, in a drop-down.
- Portal: "Close all" sits after the last tab with its name, away from the side panel button, and the filter drop-downs have even inner space.
- `cerebro-flows`: run endpoints (`GET /runs/{id}`, `next`, `approve-checkpoint`, `reject-checkpoint`, `abort`) only enforced the category gate; they now also apply the ownership gate of the run's flow definition (a `user` can no longer act on, or see, another user's run; reported as 404).

## [2.8.2] - English everywhere

### Changed
- Portal login always lands on the overview (it no longer returns to the screen the session was left on).
- Everything user- or model-facing that was still Spanish is now English: API error
  messages of `cerebro-docs`, `cerebro-flows` (including the step-by-step engine and
  the YAML schema validation errors) and `cerebro-memory` (secret-rejection message,
  Context Engine disambiguation prompt, importer truncation marker), every runtime
  message of the MCP server (errors, "not found" / "already exists" / "no access"
  notices, the moved-document `alert`, ambiguity message and learning note), the
  `skills/cerebro` skill (`SKILL.md` and its four references) and the evaluation suite
  docs and harness output (`research/alternativas.md` is now `research/alternatives.md`).
- Spanish remains only as data: the evaluation datasets (`evals/memories.yaml`,
  `evals/cases.yaml`), Spanish text-handling test fixtures and the Context
  Engine's accent-folding table.

### Added
- Repo-wide guard test (`cerebro-cli/tests/test_repo_english.py`) that fails when
  accented characters or Spanish prose appear in tracked files outside the allowed data.

## [2.8.1] - Installer and client messages in English

### Changed
- `install.sh` / `install.ps1` print English messages, and their next-step hint is now
  just `cerebro login` (interactive; username/password or token) instead of a
  token-only command.
- `CerebroConnectionError` message of `cerebro-clients` is English.

## [2.8.0] - Phase 1B: English-only CLI

### Changed
- Every user-facing string of the CLI (`--help`, menus, prompts, messages and errors)
  is now in English, matching the rest of the repository. The CLI is English-only by
  decision: no i18n layer and no language selection.
- Tests assert the English messages, and a new guard test
  (`test_english_only.py`) fails if accented characters or obvious Spanish words
  reappear in user-facing strings.

### Changed
- The CLI release is now automatic: merging to `main` a change whose newest
  CHANGELOG heading (`## [X.Y.Z]`) has no release yet builds the binaries and
  publishes release `vX.Y.Z` (the tag is created by the workflow). Manual `v*`
  tags and `workflow_dispatch` still work.

## [2.7.0] - Phase 1A: interactive CLI and user/password login

### Added
- **Interactive CLI**: `cerebro` alone opens a menu; `cerebro <module>` (or any
  group of subcommands) opens its submenu; missing required arguments are asked.
  Built on `rich` + `questionary`, walking the existing argparse tree (no second
  command definition). Never prompts without a TTY; `--no-interactive` /
  `CEREBRO_NO_INTERACTIVE` forbid it. Without a session only login is offered.
- **User/password login**: `cerebro login --user` (prompt, `--password-stdin`,
  `CEREBRO_PASSWORD`, or the discouraged inline `--password=`), `cerebro logout`,
  `cerebro user create --password`, `cerebro user set-password`.
- **cerebro-auth**: argon2id passwords, `POST /login/password`, `POST /logout`,
  `POST /users/{name}/password`, `has_password` on users, expiring session tokens
  (`api_tokens.expires_at`), per-user lockout (migration `002`). New settings
  `SESSION_TTL_HOURS`, `MAX_FAILED_ATTEMPTS`, `LOCKOUT_MINUTES`.
- `cerebro-clients`: `AuthClient.login_password`, `logout`, `set_password`.
- GitHub Actions workflow `tests.yml` running every package's suite against
  Postgres 17 + pgvector and Redis.

### Changed
- memory/docs/flows treat an expired token like a revoked one.
- `~/.cerebro/config.json` now also stores `kind`, `user` and `expires_at`.
- Docs: 44 MCP tools (was 36 in README/DEPLOY/manual), `cerebro-auth` documented as
  implemented.

### Security
- Passwords never reach the MCP layer (no tool by design); generic `401` for all
  bad-credential cases with timing equalisation; password changes close sessions.

## [2.6.1] - 2026-09-27

### Fixed
- The standalone CLI binary crashed on startup (`IndexError`) before parsing any
  arguments: `REPO_ROOT` assumed a source checkout (`Path(__file__).parents[4]`),
  which doesn't hold once PyInstaller freezes the file into a temp extraction
  directory. Found by actually running the packaged `v2.6.0` binary, not just
  building it — that release's binaries never worked and were pulled
  (`gh release delete v2.6.0`, tag removed). `cerebro backup`'s default output
  directory also no longer depends on `REPO_ROOT` (it never touched the repo
  tree to begin with) — now `~/cerebro-backups`.

## [2.6.0] - 2026-09-27

Unified authentication (`cerebro-auth`), plus remote backups and a standalone
CLI installer built on top of it.

### Added
- **`cerebro-auth`** (new module): shared `cerebro_auth` schema (`users`,
  `groups`, `user_groups`, `group_scopes`, `api_tokens`) backing every
  service's identity. Two independent gates per request — which
  modules/contexts are visible (`allowed_modules`/`module_scopes`,
  `access_level`) and who owns the content (`owner_user_id` on
  `memories`/`documents`/`flow_definitions`). `cerebro login`, `cerebro
  user`/`group` commands, 8 `auth_*` MCP tools.
- `POST /backup` on `cerebro-auth` (admin-only): streams a full `pg_dump` of
  the whole shared Postgres instance straight to the client, no buffering, no
  JSON envelope. `cerebro backup` now downloads from it instead of shelling
  out to `docker compose exec`, so it works against any deployment with an
  admin token.
- First GitHub Actions workflow (`release-cli.yml`): builds generic `cerebro`
  CLI binaries (Linux/Windows, PyInstaller) on tagged pushes and publishes them
  to GitHub Releases. `gateway/install/install.sh`/`install.ps1`, served
  statically by the gateway at `/install/*`, download the right binary
  (configurable via `CEREBRO_REPO` for forks) and leave token/URL
  configuration to `cerebro login`.

### Changed
- `cerebro-memory`/`cerebro-docs`/`cerebro-flows` lost their own local
  `api_tokens` tables and `/tokens` routes — every request now validates
  against the shared `cerebro_auth` schema (cross-schema query, same
  Postgres, no network hop).

### Breaking
- Any token issued before this release (against a service's own local
  `api_tokens` table) stops authenticating — a new token must be issued
  through `cerebro-auth` (`POST /tokens` or `cerebro token create`).

## [2.5.0] - 2026-09-23

Unified skill (previously memory-only) and internal gateway, so a deployment can
expose `/memory`, `/docs`, `/flows` behind a single port.

### Added
- Multi-file `cerebro` skill (`SKILL.md` + `references/{memory,docs,flows}.md`),
  replaces the previous memory-only skill — covers both execution and authoring
  of flows.
- `gateway` service (Caddy) in `compose.yaml`, `full` profile: routes by prefix
  (`handle_path`) to each API, host port configurable
  (`CEREBRO_GATEWAY_HOST_PORT`).

### Changed
- `DEPLOY.md`/`README.md`: the recommended external reverse proxy setup is now a
  single `reverse_proxy` to the gateway, instead of one block per service (the
  previous pattern is kept as a documented alternative).

## [2.4.0] - 2026-09-23

`cerebro-flows`: new module, a step-by-step workflow execution engine ("traffic
light") — a flow is defined in YAML and revealed to the model one step at a
time, never in full, so a blocking checkpoint is a real server-side limit
instead of an instruction the model could skip.

### Added
- `packages/cerebro-flows` package: YAML schema with referential validation
  (`schema.py`), execution engine (`engine.py`) on top of Redis (the mutable
  pointer of a run) + Postgres (versioned definitions and append-only
  `flow_run_events`), FastAPI, `001_init.sql` migration.
- `FlowsClient` in `cerebro-clients`.
- 13 `flow_*` MCP tools in `cerebro-mcp`, including `flow_validate` for
  iterative authoring without saving.
- Minimal definition CRUD in `cerebro-cli` (`cerebro flow ...`), no execution
  commands (a flow is driven by a model, not by a person typing at a CLI).
- `redis` service in `compose.yaml` (AOF persistence), `cerebro-flows-api`
  service.

### Fixed
- `from __future__ import annotations` in `cerebro_flows/api.py` broke
  FastAPI's `Depends()` resolution for nested dependencies — found while
  running integration tests against real Postgres.
- YAML "Norway problem": decision branches named `yes`/`no` were resolved as
  booleans by PyYAML's default resolver — custom loader that only interprets
  `true`/`false` as real booleans.
- `start_run` didn't mark a run as `completed` when the `entry` step itself was
  terminal with no prerequisites — centralized in `_enter_step`.

## [2.3.0] - 2026-09-23

`cerebro-docs` work block (distinct from its initial creation in `2.0.0`): real
archiving, hidden/locked categories, slug redirects, version history, and bulk
import — the 6 items that had been left open.

### Added
- Real archiving (`documents.status`): `docs_archive`/`docs_unarchive`/
  `docs_list_archived`, distinct from `docs_delete` — same pattern as
  `memory_forget` in cerebro-memory.
- `hidden` (toggleable) and `locked` (permanent, set-once-at-creation)
  categories — meant for supporting content that should never be listed (e.g.
  `cerebro-flows` reference documents).
- Bulk markdown importer (`cerebro docs import-markdown`), without distilling
  content (unlike the memory one).
- Slug redirects (`slug_redirects` table): `docs_get` prepends an explicit
  `alert` when it resolves through a redirect, so the model corrects the old
  path instead of just reporting it.
- `document_versions` reader (`docs_history`), read-only, no automatic restore.
- `002_archive_hidden_redirects.sql` migration.

### Fixed
- Defensive normalization in `docs_patch_section`: a heading passed with its
  `#`/`##` prefix included is now treated the same as without it.

## [2.2.0] - 2026-09-23

### Added
- Integration test isolation: each package drops/recreates an ephemeral
  `cerebro_test` database in a `pytest_configure` hook (not a fixture — `api.py`
  caches `get_settings()` during the *collection* phase, before any fixture
  gets to run), instead of running against the development database.

### Changed
- Host ports for all services made configurable via `.env`
  (`POSTGRES_HOST_PORT`, `CEREBRO_MEMORY_HOST_PORT`, `CEREBRO_DOCS_HOST_PORT`),
  needed to run alongside another shared Postgres on the remote test server.

## [2.1.0] - 2026-08-17

### Changed
- `cerebro-memoria` skill updated to also cover `docs_*` (previously
  memory-only), removes references to "KnowledgeOS".

## [2.0.0] - 2026-08-12

`cerebro` ecosystem: `knowledgeos` stops being a single tool and becomes a
multi-module monorepo. See `docs/ecosistema-cerebro.md` for the full definition
and the reasoning behind each decision.

### Added
- **`cerebro-docs`** (new module): repository of complete markdown documents
  (not distilled, unlike memory), categories as a formal table (FK, not
  repeated text), versioning (`document_versions`), partial per-section patches
  (`docs_patch_section`, transactional with `SELECT ... FOR UPDATE`).
- **`cerebro-clients`**: shared thin httpx SDK (`MemoryClient`/`DocsClient`),
  with no business logic of its own.
- **`cerebro-mcp`**: single MCP server (previously `knowledgeos-mcp` with
  memory only), exposes `memory_*` and `docs_*` from one stdio process.
- **`cerebro-cli`**: single CLI (`cerebro <module> <subcommand>`), includes
  cross-service `token create`/`revoke` (one secret, registered separately in
  each API, with an explicit partial-failure report if one of the two fails).
- Security and quality audit as a mandatory gate (SS15): `q` in searches
  parameterized against SQL injection, `allowed_categories` verification.

### Changed
- **Rename `knowledgeos` → `cerebro-memory`**, moved to
  `packages/cerebro-memory`, migrated to the `cerebro_memory` schema (previously
  `public`) without losing existing data.
- Single `compose.yaml`: one Postgres, one schema per module (`cerebro_memory` +
  `cerebro_docs`), never the same container for two services.
- `knowledgeos backup`/`restore` become `cerebro backup`/`restore`, still a
  simple `pg_dump`/`psql` — covers both schemas with no code change since they
  share one instance.

### Breaking
- Anything pointing at the `knowledgeos` package/CLI/MCP server stops existing
  under that name — requires reconfiguring MCP clients and reinstalling the
  CLI.

## [1.0.1] - 2026-08-08

### Fixed
- Postgres password via `.env` and host port 8005 in the VPS deployment
  (previously hardcoded).

### Added
- VPS deployment guide (`DEPLOY.md`).

## [1.0.0] - 2026-08-07

First release, under the name `knowledgeos` (before the rebrand to the `cerebro`
ecosystem and the monorepo restructuring in `2.0.0`).

### Added
- **Phase 0**: decision to build instead of adopt (documentary and empirical
  evaluation of mem0/Zep-Graphiti/Letta — none of them treats isolating
  contexts that share vocabulary as a first-class problem, see
  `decisions/000-build-vs-adopt.md`); v2 plan and initial evaluation suite.
- **Phase 1 (core)**: Postgres + pgvector, FastAPI, hybrid retrieval (RRF),
  memory supersedence, audit log, local embeddings (fastembed); MCP server with
  6 tools.
- **Phase 2**: Context Engine — automatic per-context scoping, ambiguity
  protocol (`ambiguous`/`candidates`) and `context_preferences` learning.
- **Phase 3**: lightweight memory graph — typed edges (`memory_link`),
  `memory_related` (1-hop expansion), `memory_timeline`.
- **Phases 4 and 5**: CLI, disambiguation dataset for a future local classifier,
  resolver hook (`AmbiguityResolver`/`OllamaResolver`, off by default), markdown
  importer.
- Scoped tokens (`read`/`write`/`admin`) and `allowed_contexts`, full Docker
  setup, `allowed_contexts` leak fixes found in the final audit.

[Unreleased]: https://github.com/luisjdev0/cerebro/compare/v4.0.0...main
[4.0.0]: https://github.com/luisjdev0/cerebro/compare/v3.1.1...v4.0.0
[2.6.1]: https://github.com/luisjdev0/cerebro/commit/90c4dd1
[2.6.0]: https://github.com/luisjdev0/cerebro/commit/a433869
[2.5.0]: https://github.com/luisjdev0/cerebro/commit/286e526
[2.4.0]: https://github.com/luisjdev0/cerebro/commit/75d6758
[2.3.0]: https://github.com/luisjdev0/cerebro/commit/0d17897
[2.2.0]: https://github.com/luisjdev0/cerebro/commit/0b1935c
[2.1.0]: https://github.com/luisjdev0/cerebro/commit/d7825d5
[2.0.0]: https://github.com/luisjdev0/cerebro/commit/c5c06c5
[1.0.1]: https://github.com/luisjdev0/cerebro/commit/a4e49f5
[1.0.0]: https://github.com/luisjdev0/cerebro/releases/tag/v1.0.0
