# Cerebro User Manual

Cerebro is a self-hosted "second brain" you use together with an AI assistant. It
gives the assistant a place to keep things about you and your work across
sessions — so you don't have to re-explain yourself every time you open a new
chat — and a way to run multi-step procedures without skipping steps.

This manual is for someone who already has (or will have) a running cerebro
instance, and wants to actually *use* it: through an AI assistant like Claude
Desktop or Claude Code (connected via MCP), or through the `cerebro`
command-line tool.

- Setting up the server itself (Docker, Postgres, the VPS, reverse proxy) is
  covered in `DEPLOY.md` — this manual only covers connecting a *client* to an
  instance that's already running.
- The internal architecture (database schemas, HTTP API routes, the Context
  Engine's algorithm, the flows state machine) is covered in the companion
  Technical Manual. This manual stays at the "how do I use it" level.

---

## 1. What cerebro is and isn't

Cerebro stores three different kinds of content, on purpose kept separate so
each stays good at its job:

| | Memory | Docs | Flows |
|---|---|---|---|
| What it holds | Short, distilled facts, preferences, decisions and events (1–3 sentences each) | Complete Markdown documents, never summarized or truncated | Step-by-step procedures with decisions and approval checkpoints |
| Written by | The assistant, summarizing what you told it | You (or the assistant, dictating the full text) | You (or the assistant), as a YAML definition |
| Read by | The assistant, via fast search, to recall who you are and what you've decided | The assistant, on demand, when it needs the full text of something | The assistant, one step at a time, while actually running a process |
| Analogy | A friend's mental notes about you | A shared filing cabinet | A checklist that only shows you the next box after you've ticked the current one |

### Which one do I want?

- *"Remember that I prefer replies in Spanish"* / *"We decided to use Postgres
  because Mongo raised prices"* / *"Yesterday the production server went
  down"* → **memory**. Short, will get summarized to a few sentences.
- *"Save this deployment guide"* / *"Here's the full meeting minutes, keep
  them"* / *"What does our onboarding doc say, word for word?"* → **docs**.
  Anything where the exact wording matters and nothing should be cut.
- *"Run the incident-response process"* / *"Walk me through onboarding a new
  client, step by step"* → **flows**. Anything with an order of operations,
  branching decisions, or a point where you want to approve before the
  assistant continues.

A useful rule of thumb: if you'd be upset that the assistant "helpfully"
paraphrased it, it belongs in **docs**. If you just want the assistant to
*remember* it happened or was decided, **memory** is enough — and it's
cheaper to recall later. If it has steps that should happen in order, with a
point where you want to sign off before continuing, it's a **flow**.

Memory can also point at a doc instead of duplicating it — the assistant may
save a short memory like "the deploy runbook lives at
`cerebro-docs://ops/deploy-runbook`" instead of copying the runbook's content
into memory.

---

## 2. Getting connected

Cerebro itself is a set of small HTTP services running on a server (yours, or
one someone set up for you) — see `DEPLOY.md` for how that part is installed
and configured. This section is about pointing a *client* at an
already-running instance.

There are three ways to talk to a running cerebro instance (the third, the web portal, is
covered in section 7):

### A. Through an AI assistant (MCP)

`cerebro-mcp` is a single MCP server that exposes all three modules
(`memory_*`, `docs_*`, `flow_*`, `planner_*`, `hooks_*`, `auth_*`) over stdio. It runs on
**your** machine (e.g. inside Claude Desktop or Claude Code) and talks to the
remote cerebro APIs over HTTPS. You don't call these tools yourself — you
just talk to the assistant normally, and it decides when to use them (it
follows a "cerebro" skill/protocol that tells it to check memory/docs/flows
before claiming it doesn't know something about you).

To wire it up, whoever manages your Claude Desktop config adds an entry
along these lines (Windows path shown; adjust for your OS) in
`claude_desktop_config.json`:

```json
"cerebro": {
  "command": "C:\\path\\to\\cerebro\\.venv\\Scripts\\cerebro-mcp.exe",
  "env": {
    "CEREBRO_MEMORY_URL": "https://your-cerebro-host/api/memory",
    "CEREBRO_DOCS_URL": "https://your-cerebro-host/api/docs",
    "CEREBRO_FLOWS_URL": "https://your-cerebro-host/api/flows",
        "CEREBRO_PLANNER_URL": "https://your-cerebro-host/api/planner",
        "CEREBRO_HOOKS_URL": "https://your-cerebro-host/api/hooks",
    "CEREBRO_TOKEN": "<your personal/agent token, not the root token>",
    "CEREBRO_AGENT_NAME": "claude-desktop"
  }
}
```

- All three URLs must be set explicitly — none of them falls back to
  something useful for a remote server (only to a local-development
  default), so a missing one usually means the assistant silently tries to
  reach `localhost` and fails.
- `CEREBRO_TOKEN` identifies *you* (or this particular assistant install) to
  the server — see "Managing your access" below for how to get one.
- `CEREBRO_AGENT_NAME` is just a label that shows up in cerebro's audit log
  (e.g. so you can tell "claude-desktop" wrote a memory apart from
  "claude-code").

Once that's in place, restart Claude Desktop/Code and just talk to it — ask
it something only cerebro would know ("what did we decide about the
database?") to confirm the connection works.

**Remote, no install (HTTP).** If your instance runs behind the gateway, it also serves the
tools at `https://your-cerebro-host/mcp`. Two ways to connect:

- **Sign in through the connection** (claude.ai, ChatGPT, Cursor, any MCP client where you cannot set a
  header): add a custom connector with just the URL `https://your-cerebro-host/mcp`. The client
  opens the cerebro sign-in page; if you are already signed in to the portal in that browser it
  shows your user and a **Confirm connection** button, otherwise it asks for username and password.
  Only a sign-in made in the portal counts for that button, not a CLI or connector token.
  When you confirm, the client stores the token and renews it by itself (you sign in again only if
  the connection is disabled or revoked, or your password changes).
- **A token in a header** (Claude Code, scripts): send it as `Authorization: Bearer <token>`, for
  example `claude mcp add --transport http cerebro https://your-cerebro-host/mcp --header
  "Authorization: Bearer <token>"`.

Without either the server answers 401. The documentation of your instance (`/docs`) shows the same examples,
and its API section (`/docs/api`) lists every endpoint of the HTTP API, in English or Spanish, with a
**Try it** panel that runs it with your token.

### B. Through the `cerebro` CLI

For direct or scripted use (backups, bulk imports, managing tokens, editing a
flow definition by hand) there's a companion `cerebro` command-line tool. It
reads the same kind of environment variables:

```bash
export CEREBRO_MEMORY_URL=https://your-cerebro-host/api/memory
export CEREBRO_DOCS_URL=https://your-cerebro-host/api/docs
export CEREBRO_FLOWS_URL=https://your-cerebro-host/api/flows
export CEREBRO_PLANNER_URL=https://your-cerebro-host/api/planner
export CEREBRO_HOOKS_URL=https://your-cerebro-host/api/hooks
export CEREBRO_TOKEN=<your token>

cerebro docs list
```

(On Windows/PowerShell use `$env:CEREBRO_TOKEN = "..."` instead of `export`.)

The easiest way is to log in once and let the CLI remember it:

```bash
cerebro login --url https://your-cerebro-host --user ana      # asks for the password
cerebro login --url https://your-cerebro-host --token <token>  # or with a token
```

Or just type `cerebro` and answer the questions (see "Interactive mode" in
section 6). See section 6 below for the full command reference.

---

## 3. Using memory day to day

You never call memory tools directly — you just talk, and the assistant
decides what's worth keeping. That said, it helps to know what's actually
happening under the hood so you can tell it what you want.

### The four kinds of memory

- **Semantic** — a stable fact or preference. *"I use Next.js on the
  marketing site project."* *"I prefer replies in Spanish."*
- **Episodic** — something that happened, at a point in time. *"On September
  20th the production server went down for about two hours."*
- **Procedural** — how something is done. *"Deploys are done with `make
  deploy` from `main`."*
- **Decision** — a choice, and (importantly) *why*. *"We chose Postgres over
  MongoDB because Mongo's pricing changed."* A decision without its reason
  isn't saved as a decision — the assistant should always capture the "why."

You'll notice the assistant condenses what you say into 1–3 self-contained
sentences, with relative dates ("yesterday") turned into absolute ones. That's
intentional: memory is meant to be fast to search later, not a transcript of
the conversation.

### Contexts, and why the assistant sometimes asks "which one?"

Memories live in **contexts** — separate buckets so things that shouldn't mix
don't (your personal finances vs. a client's project finances, for example).
When you say something and it's genuinely unclear which context it belongs
to, the assistant's search can come back "ambiguous" instead of guessing —
you'll see it ask something like *"Is this about the Acme project or your own
freelance work?"* Answering once teaches the system to resolve similar
questions on its own next time, so this should get rarer over time in a given
area, not more frequent.

You can also just ask *"what contexts do you have for me?"* if you want to
see how your knowledge is organized.

Everyone who can see a context or a category can add to it, but only the person
who created it, or an administrator, can rename or edit it. What the system
learns from your answers is yours: it does not change how other people's
searches are scoped.

### Updating, forgetting, and linking

- **Something changed** ("actually we moved to a bigger VPS") → ask the
  assistant to update it. It keeps the old version in history rather than
  leaving two competing memories around.
- **Something should stop being remembered** — ask the assistant to forget
  it. By default this is a soft delete (recoverable); only ask for a
  permanent/hard delete if you specifically need something sensitive
  (accidentally stored) gone for good, and expect the assistant to confirm
  before doing that.
- **Something only matters for a while** → the assistant can save it as
  short-term: after 7 days (or the days, or the date and time, you say) it stops showing up, without
  being deleted, and you can ask to keep it for good.
- **A context has grown long** → ask the assistant to compact it. It writes a
  few summaries that replace many memories, shows you before and after, and
  applies them only when you confirm. Nothing is deleted and it can be undone.
- **Two memories are related** (a decision and the event that caused it, a
  procedure and the project it belongs to) — the assistant can link them so
  that browsing one surfaces the other.

If you ask "what do you know about me?" and the assistant says it searched
and found nothing, that's an honest empty result, not the assistant being
lazy — see the Troubleshooting section.

---

## 4. Using docs day to day

Size limits: a document takes up to 1,000,000 characters and a memory up to 20,000, both with
titles up to 500. Flow YAML takes up to 256 KB and no anchors or aliases.

Docs are for anything where you want the **exact text** kept — guides,
meeting notes, runbooks, specs. Nothing here gets summarized.

### Creating and reading

Just ask: *"Save this as a doc"* (paste or dictate the content), or *"Save
our meeting notes from today under the `meetings` category."* The assistant
needs a **category** for anything it saves — if you don't specify one, it
will check what categories already exist and either use one that fits or ask
you (or, rarely, propose a new one). Each document lives at a path like
`/category/slug` (e.g. `/ops/deploy-runbook`).

To read something back: *"What does the deploy runbook say?"* or *"Show me
the onboarding doc"* — the assistant will search by title/content if you
don't know the exact path, or fetch it directly if you do. Lists and searches
only show the assistant a short excerpt and the size of each document; it opens
the ones it needs. For a long document it first gets the list of headings and
then reads only the sections it needs.

You can also ask for a document to be updated in full (*"replace the
runbook with this new version"*) or edited in just one section (*"update the
'Rollback' section of the runbook to say X"*) without touching the rest of
the document.

### Categories: archived, hidden, and locked

- **Archived** documents are the "soft delete" of docs — they stop showing up
  in normal lists/searches, but nothing is lost, and you (or the assistant)
  can bring one back by asking. A true, permanent delete is a separate,
  deliberate action the assistant should only do when you've clearly asked
  for it, since it removes the document's entire history for good.
- **Hidden** categories don't show up when you ask "what categories exist?"
  or in ordinary listings — but a document inside one can still be opened if
  you (or the assistant) know its exact path. This is mostly used for
  internal/reference material that isn't meant to clutter your normal view,
  not something you'd typically ask for yourself.
- **A finished project** can be archived as a whole: ask to archive its
  memory context, its document category, its flow category or a single flow.
  It stops showing up and takes no changes, nothing is deleted, and you can
  still ask for it by name or restore it. Only its creator or an administrator
  can (a single flow: whoever can edit it).
- **A project with an end date** → its context can be temporary: from that date
  it behaves as archived, and restoring it makes it permanent.
- **Locked** additionally means a hidden category can never be made visible
  again. This is rare and deliberate — if the assistant is about to lock a
  category, it should be sure, since there's no tool to undo it.

### Taking a category somewhere else

A category of documents or of flows can be **exported** as a `.zip` of plain files (Markdown or YAML) and
**imported** here or in another instance: **Export** in the category's panel and **Import** next to **New
category** in the portal, `cerebro docs|flow category export|import` in the terminal, or by asking your
assistant, which hands you the file or a temporary link without reading it. Before importing you see what is
new and what already exists; existing items are skipped unless you ask to replace yours.

### When a document moved: redirects

If a document's category or slug is renamed, the old path doesn't just break.
Ask for it by the old path and the assistant will still find it — but it will
tell you it moved and give you the new location, something like: *"Note: this
document used to live at `/guides/deploy` — it's now at
`/ops/deploy-runbook`."* That's not a bug notice, it's the assistant doing
its job: it should also stop using the old path afterward, including fixing
any memory or other document where the old path was written down. If you see
that message, you don't need to do anything except start using the new path
yourself.

---

## 5. Using flows day to day

A flow is a defined, multi-step procedure — an incident checklist, an
onboarding process, anything with a fixed sequence, branching decisions, or a
point where you want to approve before the assistant keeps going.

### What it feels like when a flow runs

You (or the assistant) start a flow by name, and from that point on the
assistant only ever sees **one step at a time** — never the whole procedure
up front. This is deliberate: it's not that the assistant is being asked
nicely not to skip ahead, it *cannot* see step 5 until step 4 is done. So
when you're watching a flow run, expect it to narrate one step, do the work
for that step with its normal tools, and then ask for the next one — not to
dump the whole plan on you at once.

Some steps are decisions: the assistant tells you (or figures out from what
just happened) which branch applies, and the flow continues down that path.

### Checkpoints

Certain steps are marked as **checkpoints** — the flow deliberately stops and
waits for your explicit approval before continuing. This is usually placed
right before something consequential (e.g. actually creating a ticket,
deploying something, or closing an incident). The assistant should ask you in
plain language before approving a checkpoint, the same way it would before
any other hard-to-undo action.

If you say no, the flow doesn't just stop — it's routed back to whatever
earlier step the flow's author designated (often "go back and investigate
more"), so rejecting a checkpoint is a redirect, not a cancellation.

### Abandoning a flow

If you decide partway through that you don't want to continue a process at
all, just tell the assistant to stop/abandon it. That's different from
rejecting a checkpoint (which loops back) — abandoning ends the run for good
and is recorded as such. An abandoned or simply-forgotten flow doesn't hang
around forever either way: an inactive run eventually expires on its own, but
if you already know you're not continuing, saying so explicitly leaves a
cleaner record than just walking away from it.

---

## 5b. Following projects with the planner

The planner keeps what a project has to get done: **stages** in order, and in each one **tasks** that are
pending, in progress, blocked (with the reason) or done, with optional start and due dates (each with an optional time of day: without one it means all day; with a due time the task is overdue once that moment passes, and the calendar shows it as a block). Progress is the
tasks done out of all of them; a stage is done when all its tasks are.

Follow them in the web portal (**Planner**, section 7), ask your assistant ("how is the website project going?",
"add a task to publish the landing page for Friday", "mark it blocked, we are waiting for the logo") or use the
command line:

```bash
cerebro planner project create web "Website" --stage Design --stage Build --target-date 2027-03-31
cerebro planner task add web "Draft the home page" --due-date 2027-01-15
cerebro planner board web
cerebro planner task list --due overdue
```

Only the project's creator or an administrator changes the project or its stages. Finished with it? Archive it
(`cerebro planner project archive web`): nothing is deleted and it can be restored.

**A project brings its own memory context and document category**, named after it, unless you link existing
ones (`--memory-context`, `--docs-category`). Whoever can use the project has full access inside them,
including to what others wrote. They are archived with the project, and **deleting the project deletes them
with everything inside**, for good; `cerebro planner project delete-preview web` shows how much that is.
Linked ones are left alone.

---

## 5c. Scheduled hooks (administrators)

A **hook** is something the server does at a set time: it calls a webhook, or runs a command or `.sh` script.
It runs once (`--at`) or repeatedly (`--cron`, five fields), in the time zone you give.

```bash
cerebro hooks preview --cron "0 7 * * 1-5" --timezone Europe/Madrid
cerebro hooks create --help
cerebro hooks list
cerebro hooks run <name> --wait
cerebro hooks runs <name>
cerebro hooks script upload cleanup.sh
```

Headers marked secret are stored encrypted and never shown again. Commands run in a separate container that
whoever hosts the server has to turn on (`cerebro hooks status` says whether it is available). You can also ask
your assistant ("call that address every morning at 7"); it should confirm with you first.

In the web portal they are under **Schedules**: the list with its run history, a tab to create or edit one and test
it before saving, and **Scripts** to upload `.sh` files. Only administrators see the section.

---

## 5d. Connected calendars

Your calendar can synchronize events both ways with Google Calendar, Outlook and CalDAV accounts such as iCloud.
An administrator sets up Google and Microsoft once; you connect your own account (`cerebro calendar connect
google|microsoft|caldav`), pick its calendars (`account-calendars`, then `link`, with `--read-only` if you do not
want changes sent) and that is all. The most recent change wins, only what you delete is deleted at the provider,
and disconnecting deletes nothing there. Meetings with guests and a few things cerebro cannot rewrite stay
read-only. Your accounts are yours alone. Details, including what an administrator does at each provider:
`/docs/server/calendar-sync` on your server.

## 5e. Calendars on your phone and computer

The calendar app of your phone or computer can read and change your calendars over CalDAV. In the portal, open
**Calendar › Devices**, **Connect device**, and type the server, your user name and the app
password it shows (once) into the app (iPhone: a CalDAV account; Android: DAVx5; Thunderbird). Each device has
its own password, which works for nothing else and can be revoked there. The server needs HTTPS. Details:
`/docs/server/calendar-sync#devices` on your server.

## 6. The `cerebro` CLI

The CLI is organized as `cerebro <module> <subcommand>`, plus a few
cross-cutting commands with no module prefix. It's a thin wrapper over the
same HTTP APIs the assistant uses — useful for scripting, bulk operations,
and anything administrative that doesn't need a conversation.

Note the asymmetry: day-to-day memory use (searching, remembering, updating,
forgetting) is only exposed through the assistant/MCP, not the CLI — the CLI
covers memory administration (stats, bulk import, tokens), while **docs** and
**flows** have full CRUD available from the CLI as well, since those are
often edited directly as files.

### `cerebro memory ...`

| Command | What it does |
|---|---|
| `cerebro memory stats` | System statistics (same as the API's `/stats`). |
| `cerebro memory export-disambiguations [--output FILE] [--resolved-only]` | Exports the context-disambiguation log to JSONL. |
| `cerebro memory import-markdown <path> --context SLUG [--type TYPE] [--dry-run] [--create-context] [--context-description TEXT]` | Bulk-imports memories from existing Markdown files (a file or a directory, recursively). |

### `cerebro docs ...`

| Command | What it does |
|---|---|
| `cerebro docs category create <slug> [--name NAME] [--description TEXT] [--hidden] [--locked]` | Creates a category. `--locked` requires `--hidden` and is permanent. |
| `cerebro docs category list [--include-archived]` | Lists categories. |
| `cerebro docs category archive <slug>` / `unarchive <slug>` | Archives or restores a whole category. |
| `cerebro docs category rename <slug> <new_slug> [--name] [--description] [--hidden \| --visible]` | Renames/edits a category (pass the same slug twice to only change name/description/visibility). |
| `cerebro docs category delete <slug> [--force]` | Deletes a category; fails if it has documents unless `--force` (cascades). |
| `cerebro docs category export <slug> [--output FILE] [--force]` | Writes the category and its documents to a `.zip`. |
| `cerebro docs category import <file> [--slug] [--name] [--existing skip\|replace] [--dry-run]` | Imports such a `.zip`. |
| `cerebro docs save <category> <title> [--content-file FILE] [--slug SLUG]` | Saves a brand-new document (reads content from stdin if no `--content-file`). Fails if the slug already exists in that category. |
| `cerebro docs get <category> <slug>` | Reads a document by its exact path. |
| `cerebro docs list [--category SLUG] [--archived] [--limit N] [--offset N]` | Lists documents (most recent first). |
| `cerebro docs search <query> [--category SLUG] [--limit N] [--offset N]` | Full-text search over title + content. Ignores accents and Spanish plurals; if no document has every word, shows those with at least half. `"a phrase"`, `-word` and `or` work. |
| `cerebro docs update <document_id> <title> <category> [--content-file FILE] [--slug SLUG]` | Full replacement of an existing document (can move it to another category). |
| `cerebro docs patch-section <document_id> <heading> <replace\|append\|insert_after\|insert_before\|delete> [--body TEXT \| --body-file FILE] [--create-if-missing] [--new-heading-level N]` | Partial, section-only edit by heading. |
| `cerebro docs delete <document_id> [--yes]` | Permanently deletes a document and its whole version history. |
| `cerebro docs archive <document_id>` / `cerebro docs unarchive <document_id>` | Soft-delete / restore. |
| `cerebro docs history <document_id>` | Lists a document's previous versions. |
| `cerebro docs import-markdown <path> --category SLUG [--dry-run] [--update]` | Bulk-imports whole documents from Markdown files. |
| `cerebro docs stats` | Categories/documents/versions statistics. |

### `cerebro flow ...`

| Command | What it does |
|---|---|
| `cerebro flow category create <slug> <CODE> [--name] [--description]` | Creates a flow category; `CODE` is the short uppercase prefix used in flow ids (e.g. `INC` → `INC-1`, `INC-2`...). |
| `cerebro flow category list [--include-archived]` | Lists flow categories. |
| `cerebro flow category archive <slug>` / `unarchive <slug>` | Archives or restores a flow category. |
| `cerebro flow category export <slug> [--output FILE] [--force]` | Writes the category and its flows to a `.zip`. |
| `cerebro flow category import <file> [--slug] [--name] [--code] [--existing skip\|replace] [--dry-run]` | Imports such a `.zip`. |
| `cerebro flow archive <code>` / `unarchive <code>` | Archives or restores one flow (its creator or an admin). |
| `cerebro flow validate --yaml-file FILE` | Validates a flow YAML definition without saving it. |
| `cerebro flow save <category> --yaml-file FILE [--code CODE]` | Saves a new flow definition. A `CODE` you give must be `<category code>-<number>`; without it the next one is assigned. |
| `cerebro flow get <code>` | Reads a flow's full YAML by its code. |
| `cerebro flow diagram <code> [--version N]` | Prints the flow as a Mermaid flowchart (paste it into any Mermaid renderer; the portal draws it for you). |
| `cerebro flow list [--category SLUG] [--limit N] [--offset N]` | Lists flow definitions. |
| `cerebro flow update <code> --yaml-file FILE` | Replaces a flow's YAML (new version; runs already in progress keep the version they started with). |
| `cerebro flow delete <code> [--yes]` | Permanently deletes a flow definition and its run history. |
| `cerebro flow stats` | Categories/flows/runs statistics. |

Actually *running* a flow step by step is done by a model via MCP
(`flow_start`/`flow_next`/etc.), not from the CLI — the CLI is for authoring
and managing definitions.

### How big is what I have stored

| Command | What it does |
|---|---|
| `cerebro size [--module memory\|docs\|flows\|planner] [--scope SLUG] [--top N]` | Tables with the size in characters of your content: per context (memory), category (docs, flows) or project (planner), with totals and the largest documents and flows (`--top`, default 10, max 50). `--scope` is a context, category or project and needs `--module`. |

It counts only what you can see in the listings; hidden document categories are left out unless
named with `--scope`. A module your token cannot access is reported and the others still print.
An assistant has the same figures through the `content_size` tool, so it can judge the cost of
reading something before loading it, or suggest what to compact.

### Interactive mode

You don't have to remember any command:

- `cerebro` on its own opens a menu with everything you can do.
- `cerebro docs` (or `memory`, `flow`, `user`, `group`, `token`...) with nothing
  after it opens that module's submenu.
- If a command is missing a required argument (`cerebro docs get` without a
  slug), the CLI asks for it.
- **Without a saved session, the only thing on offer is logging in** (user and
  password, or a token, plus the gateway URL). Once logged in, you get the full
  menu.

Prompts only appear in a real terminal. In scripts, pipes and CI nothing is ever
asked: a missing argument fails with a clear message, as it always did. Add
`--no-interactive` (or set `CEREBRO_NO_INTERACTIVE=1`) to forbid prompts even in
a terminal.

### Logging in

| Command | What it does |
|---|---|
| `cerebro login --url URL --user NAME` | Logs in with user and password. The password is asked with a no-echo prompt. |
| `cerebro login --user NAME --password-stdin` | Reads the password from standard input (`echo ... \| cerebro login ...`). |
| `CEREBRO_PASSWORD=... cerebro login --user NAME` | Password from the environment variable. |
| `cerebro login --user NAME --password=VALUE` | Password inline, like `mysql --password=`. **Insecure**: it stays in your shell history and is visible in `ps`. Only for when nothing else works. |
| `cerebro login --url URL --token TOKEN` | Logs in with a token created by an admin. |
| `cerebro logout` | Ends the session (revoked on the server for password logins) and deletes the saved credentials. |
| `cerebro user create NAME [--password]` | Admin: creates a user, optionally with a password (without a value, it asks). |
| `cerebro user set-password NAME` | Admin: sets anyone's password. A user changing their **own** adds `--current-password`. Changing a password closes that user's open sessions. |

A password login creates a **session**. In the portal it lasts 12 hours. In the **CLI** it **does not
expire**: you log in once. The stdio MCP server reuses that saved login, so it never needs
re-authenticating either. It ends when you run `cerebro logout`, when an administrator revokes or disables
it, or when the password changes; then the CLI tells you to log in again. Treat `~/.cerebro/config.json`
as a secret: whoever copies it stays signed in until you revoke that session. After five wrong passwords, sign-in to that account
from your address is refused for 15 minutes. Users created before passwords existed keep working with
their token; an admin can give them a password with `cerebro user set-password`.
There is deliberately no assistant/MCP tool for passwords: a secret must never
pass through the model.

### Cross-cutting commands

| Command | What it does |
|---|---|
| `cerebro token create <name> --scopes read,write[,admin] [--contexts slugs] [--categories slugs]` | Creates one cross-service token (prefixed `cbr_`), registered on every service that supports it in a single operation. Prints the secret once — save it as `CEREBRO_TOKEN`. |
| `cerebro token revoke <name>` | Revokes a cross-cutting token everywhere it's registered. |
| `cerebro backup [--output DIR]` | `pg_dump` via `docker compose`, covering both the memory and docs schemas. |
| `cerebro restore <file> [--yes]` | Restores a backup produced by `cerebro backup`. **Destructive** — asks for confirmation unless `--yes`. |

If `cerebro token create` succeeds on one service but fails on another
(partial failure), the CLI reports it per-service and exits with an error;
re-running the same command is safe and reuses the same secret rather than
creating a duplicate.

---

## 7. The web portal

Besides the assistant and the CLI, cerebro has a web portal: the same memories,
documents, flows and projects, in a browser. It is served by the instance itself, at its root
address (for example `https://your-cerebro-host/`). It is available in English and Spanish and in
light and dark themes. By default both follow your system: the theme of the operating system and the
language of the browser (English for anything that is not Spanish). The sign-in screen lets you pick
light, dark or system, and English (US flag), Spanish (Spain flag) or system; inside the portal, the two buttons at the top right
(a theme icon and a flag) open the same choices. The choice is remembered in that browser.

The portal loads nothing from other sites: a remote image in a document is shown as a link to it.

### Signing in

The sign-in screen also shows how to connect to this instance, ready to copy: installing the CLI on
Windows or Linux, and the `/mcp` address for assistants. Its footer shows the cerebro version.

Use the **username and password** an administrator gave you. The very first one is the
*master user* of the deployment, defined by `ADMIN_USER` / `ADMIN_PASSWORD` in the server's
`.env` (see `DEPLOY.md`); it creates everyone else. After too many wrong passwords, sign-in is
refused for a few minutes.

A portal session lasts 12 hours by default. When it ends — it expired, an administrator closed it, or
you signed out in another tab — the portal takes you back to the sign-in screen with a notice,
and signing in again returns you to the page you were on. You only see the modules your account
is allowed to use.

### Getting around

The top bar has the search field (`Ctrl+K`, or `⌘K` on a Mac, finds any screen), the theme and
language buttons and your account menu (name, access level, sign out). The sidebar has these
categories, **Memory** (Contexts and Records), **Documents** (Categories and Documents), **Flows**
(Categories, Flows and Runs), **Planner** (Projects, My tasks and Timeline) and **Administration** (Users, Groups, Tokens, Logs and Backup;
administrators only): pick one and then a screen below it. Every screen opens in its own **tab**, once: choosing it again takes you to that tab.
A document, a flow or a project also opens in a tab of its own. Switching tabs brings back what was open in the screen (a memory, a category, a run), but not
what you had typed in its filters (the context filter of Records, which is part of the address, is
kept). **Home** is always the first tab. Each screen keeps its own address,
so links, the browser's back and forward buttons and reloading work as usual. Open tabs and the
sidebar sizes are remembered per user in that browser.

### My account

Open the menu with your name (top right) and choose your profile (**Profile**). Everyone has this page:

- **Profile**: your username, level, groups and the date you were added. You can change your **email** and save it.
- **Password**: enter the current one and the new one (at least 10 characters) twice. Changing it closes all your
  sessions, on every device and connector, and you sign in again.
- **Sessions and access**: where you are signed in (Portal, CLI or MCP connector; a dash means it is not known),
  since when and until when. **Close** ends one of them; a closed connector has to be connected again. The session
  you are using is marked and is ended by signing out. **Close the other sessions** ends all the rest.
- **Preferences**: theme and language, the same choices as the buttons at the top right.

The master user has no profile to edit: its password is changed in the server's `.env`.

### What's in it

- **Home (Overview)** — a figure per module that links to it; the activity calendar, filtered by
  module and showing the last 12 months or a given year; and a chart card per module that switches
  between the evolution per month and the distribution by context or category. **Reorder blocks**
  shows the handles to drag the blocks (with the keyboard too: focus a handle, `Space`, arrows,
  `Space`), and **Restore default layout** undoes it.
- **Memory › Contexts** — your contexts as cards or as a sortable table (the choice is kept in the
  browser), with how many memories each holds. Search by name, identifier or description, or filter
  by kind. Pick one to edit or delete it in the panel at the side (deleting one that holds memories
  deletes them too, after asking); **View records** opens its memories. The table sorts by its
  columns, the weight bar included. **Archive** takes a context out of lists and searches, and
  **Archived** lists those with **Restore** (its creator or an administrator). The edit panel lists the
  compactions that can be undone, with what each one replaced and **Undo**; compacting itself is
  something you ask the assistant for. The new and edit forms have an **Expiry** list (Permanent,
  1, 7 or 30 days, or **Other…** for a date and time) for temporary contexts.
- **Memory › Records** — search memories by meaning or browse them by context, type and status, and
  sort by any column. **Expires** shows when a short-term memory stops showing, and **Make permanent**
  in its panel removes the expiry. Pick one to read it, with its details and related memories, in the panel at the
  side, where you can edit it (a content change keeps the previous version) or forget it; **New
  memory** opens its form in the same place. Both forms have the same **Expiry** list. The panel's width can be dragged; on small screens it
  covers the page. What you have typed and not saved survives switching tabs, and you are asked
  before it is discarded.

- **Documents › Categories** — your document categories as cards or as a sortable table (the choice
  is kept in the browser), with how many documents each holds and when one last changed. Search by
  name, identifier or description, or filter by visibility. Create, edit (including hiding it) or
  delete one in the panel at the side; only its creator or an administrator can edit it, and only an
  administrator can delete it. **View documents** opens the list filtered by it. Hidden categories
  are listed here (filter by **Hidden**), where they can be shown again unless they are locked; the
  pickers and filters of other screens leave them out. **Archive** and the **Archived** list with
  **Restore** work as in contexts.
- **Documents › Documents** — search all documents (a fragment of a word is enough, in the title or the
  text) or browse them by category and status (active,
  archived, all), and sort by any column. **New document** opens a panel at the side where you write
  one, import `.md`/`.txt` files (several at once, also by dropping them) or add a category.
- **A document** — picking one in the list opens it in its own tab. The text is in the middle; the
  sidebar has **On this document** (its headings: click to jump, the current one is highlighted),
  its details, its previous versions and **Delete**. Drag the edge of the sidebar to change its
  width, as in the other side panels; a long list of headings scrolls on its own. The top bar switches between the preview and
  the Markdown source, copies or downloads it, archives or restores it, and **Edit** opens the editor
  in the same tab. Unsaved changes survive switching tabs, and you are asked before they are lost
  (closing the tab, reloading or signing out). On narrow screens the sidebar goes below the text.

  In the tables of the Memory and Documents screens, drag the edge of a column header to change its width (double click
  it to return to the automatic width) and drag a header to move the column (with a finger, press and
  hold). With the keyboard, each header has a handle to move and one to resize. The first column, and
  the row actions of Contexts, stay where they are. The layout is kept in the browser for each table;
  **Reset columns** restores it. Records starts ordered by the last update, newest first.
- **Flows › Categories** — your flow categories as cards or as a sortable table, with how many flows
  each holds, and search. Create, edit or delete one in the panel at the side (the identifier and the
  run code cannot change once created). **View flows** opens the list filtered by it. **Archive** and
  the **Archived** list with **Restore** work as in contexts.
- **Flows › Flows** — the definitions as a table (code, name and description, category, version,
  last update), with search, a category filter, sorting and paging. **New flow** opens a panel at the
  side where you write the YAML, validate it and save it. **Archived** lists the flows archived one by
  one, with **Restore**.
- **A flow** — picking one in the list opens it in its own tab, with its diagram (zoom, drag, full
  screen, export to PNG, SVG or PDF, or the Mermaid source as a `.mmd` file) or its YAML. The sidebar
  lists its steps (pick one to find it in the diagram or the YAML), its details, the documents it
  references (with an **Upload** button when one is missing), its previous versions and **Delete**.
  The top bar archives or restores the flow (its creator or an administrator), and **Edit** changes the
  YAML in the same tab; unsaved changes are kept and asked about as in documents.
- **Flows › Runs** — runs in progress or finished (status, current step, start and duration), filtered
  by category, status or those awaiting your approval, and searched by flow name, flow code or run id.
  Pick one to see its details and timeline in the panel at the side, and **Open the flow** from there.
  Runs are read-only here: approving or rejecting a checkpoint is done through the assistant or the
  CLI.

  The tables of Flows and Runs have resizable and movable columns too, as described above.

- **Planner › Projects** — a card per project with the tasks done, target date and current stage; **View
  board** opens it in its own tab. **New project** creates one, optionally with its first stages. Picking a
  card edits it in the panel at the side (name, description, target date, linked memory context and document
  category), archives or deletes it; its creator or an administrator. **Archived** lists those with **Restore**.
- **A project** — links to its context and category, its progress, and two views. **Board** has the columns
  Pending, In progress, Blocked and Done, a filter by stage and **New task**; drag a card with the mouse, or
  hold it with a finger, or press `Space` and use the arrows. Picking a card opens the task at the side.
  **Stages** lists them in order with their progress; add, rename, set dates, reorder or delete them.
- **Planner › My tasks** — the same board across every project you can see, filtered by project and by date
  (overdue, this week, no date).
- **Planner › Timeline** — the dates of every project, or of one, on a time axis, by weeks or months, filtered
  by project, status and assignee (a task's assignee is whoever created it). All projects: a row each with its
  progress and target, opening to its stages. One project: stages, their tasks coloured by status and the
  target. Picking a bar or a name opens it in the panel at the side. Where you may edit, drag a bar to move its
  dates or an end to change one (`Escape` cancels; with a finger, hold first).

Administrators also see an **Administration** category. Its lists work like the others above:
filters and search on top, **Clear filters** and **Reset columns** next to the main button, and a
panel at the side to read, create or edit (click the open row again to close it; unsaved changes are
asked about first). The tables of Users, Groups and Tokens have resizable and movable columns.

- **Users** — name, email, level, groups, how they sign in and creation date, filtered by level and
  by active or inactive. The panel changes email, level (`user`, `owner`, `admin`) and groups with
  one **Save**, sets or resets the password on its own, and deactivates or reactivates the user.
  Users are deactivated, not deleted, and the last active admin cannot be removed or demoted.
- **Groups** — cards or a table. The panel sets the name (the slug is fixed once created), the
  members and, per module, whether the group reaches it and everything in it or only some contexts,
  categories or projects. Groups can be deleted; their members stay.
- **Tokens** — tokens for agents, the CLI and integrations, owned by a user or a service. A new one
  shows its secret **once**, in the panel: copy it then, it is not kept anywhere. The **Active**
  switch in the row turns a token off and on without losing it; **Revoke**, in the panel, removes it
  for good. Sign-in sessions are hidden unless you check **Show sessions**.
- **Logs** — what each module has recorded, as raw lines, newest first, with a filter over the
  loaded lines, a live mode, copy, download and loading older lines. Only memory and flows record
  logs today; more sources appear as other modules do.
- **Backup** — downloads a full copy of the database as a `.sql` file. It contains token and
  password hashes, so keep it private. There is no restore from the portal.

---

## 8. Managing your access

Cerebro authenticates every request with a **token**, and every token carries
one or more **scopes**:

- **`read`** — search and fetch memories, documents, flows and tasks.
- **`write`** — create and update them (remember, save, patch, run flow
  steps, etc.).
- **`admin`** — manage tokens and other administrative operations. Reserve
  this for whoever administers the instance, not for a day-to-day assistant
  connection.

A token can also be scoped to specific **contexts** (for memory),
**categories** (for docs and flows) or **projects** (for the planner) — meaning it can only see/touch that slice of your
data, rather than everything. An administrator's token is never scoped this
way: it reaches everything. This is how you'd set up, say, a
client-specific integration that shouldn't be able to read your personal
notes.

### How do I get one?

You don't create your own token from inside a chat with the assistant — a
token is created by whoever administers your cerebro instance (you, or
whoever set it up for you), using the CLI with the **root** token from the
server's `.env`:

```bash
# One token, registered on every module that supports it:
cerebro token create claude-desktop --scopes read,write
```

The secret is printed **once** — save it somewhere safe (a password manager),
because it can't be retrieved again later, only revoked and recreated.
Day-to-day, you'd use a `read,write` token for your assistant connection, and
keep `admin`-scoped tokens (and the root token) for actual administration.

### What can a person with the `user` level see?

Signing in with a password, they use memory, documents, flows and the planner, and see what
they created. If one of their groups names contexts, categories or projects one by one,
they can also read everything in those, whoever created it: they cannot edit,
delete or archive it, or run someone else's flow. The exception is the context and category of a
project they can use, where they have full access. A group that gives a whole
module without naming any shows them nothing of other people's.

### What can mine do?

If you're not sure what a token you're using is scoped to, ask whoever set it
up, or (if you are an admin) look at Administration › Tokens in the portal
(the value itself is never shown again, only its name and scopes). If the
assistant reports a permission-denied error when trying to do something (e.g.
save a memory with a `read`-only token), that's this scoping working as
intended — the fix is to get a token with the right scope, not to work around
it.

---

## 9. Troubleshooting / FAQ

**"The assistant says it doesn't know me / has no memory of this."**
This usually means it searched and genuinely found nothing — not that
something is broken. Cerebro's protocol specifically forbids the assistant
from claiming ignorance *without* searching first, and forbids it from
inventing a memory that isn't really there. So an honest "I checked and
there's nothing saved about that" is the system working correctly, not a
bug. If you know you told a *different* assistant/session about it, remember
that only things explicitly saved to cerebro persist — a fact mentioned in
passing in a chat that was never "remembered" isn't retrievable later.

**"A document link says it moved."**
That's a redirect alert (see section 4) — the document was renamed or moved
to a different category, and cerebro is telling you (via the assistant)
where it lives now instead of just failing. It's informational, and the
assistant should already be updating any stale references it finds — you
don't need to fix anything yourself.

**"A flow won't let me skip ahead / the assistant won't tell me what's coming next."**
That's by design (see section 5): the server only reveals one step at a
time, on purpose, so a checkpoint can't be worked around by reading ahead.
If you want to know the overall shape of a flow before running it, ask
whoever manages your instance to show you the flow's definition (`cerebro
flow get <code>`) — that's a separate, deliberate "look at the whole
recipe" action, distinct from actually running it.

**"The assistant asked me which project/context something belongs to."**
That's the Context Engine declining to guess when it's genuinely ambiguous,
rather than silently filing something under the wrong bucket. Answer it
once and similar questions in that area should stop coming up.

**"I got a permission/scope error."**
Your token doesn't have the scope needed for that action (see section 8).
Ask whoever administers your instance for a token with the right scope.

**"The assistant can't reach cerebro at all."**
Check that all three URL environment variables are set for your MCP client
(`CEREBRO_MEMORY_URL`, `CEREBRO_DOCS_URL`, `CEREBRO_FLOWS_URL`) — none of
them fall back to a working default for a remote server — and that
`CEREBRO_TOKEN` is set and hasn't been revoked. If it still fails, that's a
deployment/connectivity issue; see `DEPLOY.md`.
