# cerebro-memory (`memory_*`)

Distilled memory: facts, preferences, decisions and events reduced to 1–3
self-contained sentences. It is not a conversation archive — it is a curated
summary, meant to be retrieved quickly and to guide reasoning, not to
reconstruct the full conversation.

## Tools

| Tool | Use it to |
|---|---|
| `memory_search` | Retrieve facts/decisions/events before answering. First call by default. |
| `memory_contexts` | See the existing contexts and their descriptions (a `user`-level account only sees those it has a part in; see `SKILL.md`). |
| `memory_create_context` | Create a new context ONLY if no existing one fits. |
| `memory_update_context` | Edit a context's name, kind or description (the slug never changes). Keep descriptions clear: the Context Engine uses them. Only the context's creator or an admin can; on that error, tell the user. `archived=true` archives a finished context and `false` restores it, only when the user asks: it leaves listings, searches that don't name it and stats, takes no new or changed memories, and still returns its memories when named (`memory_contexts(include_archived=True)` lists them). |
| `memory_compact` | Replace many memories of a context with summaries you write. Only when the user asks (see below). |
| `memory_delete_context` | Permanently delete a context (admin-only, irreversible). Without `force` it fails if the context still has memories; use `force=true` only if the user explicitly asked, after confirming how many memories it holds. |
| `memory_remember` | Save something new that is worth keeping long-term. |
| `memory_update` | A stored fact changed (new version, keeps history). |
| `memory_forget` | The user asks to forget something, or a memory became obsolete with no replacement. |
| `memory_link` | Connect two existing memories (decision→cause, procedure→project…). |
| `memory_related` | See a memory's 1-hop neighbors (relations + versions). |
| `memory_timeline` | "What happened in X lately?" — events and decisions by date. |
| `memory_stats` | The user wants to see the system's state/learning (only what they can read). |
| `content_size` | How many characters the memories of each context take (`module="memory"`, `scope=<context>`), e.g. to decide what to compact. |

## Searching: `memory_search`

- Write the query in natural language, as the question you are trying to
  answer.
- **Omit `context` by default**: the Context Engine decides on its own
  (automatic scoping). Pass it only if you already know for certain which
  context it is.
- **If the response carries `ambiguous: true`**: `results` is empty on
  purpose. `scope_decision.candidates` lists the possible contexts (`slug`,
  `score`, `description`) and `scope_decision.results_by_candidate` a few
  memories of each as evidence, their `content` cut to 200 characters (`…`):
  search with `context` to read them whole. Decide yourself (using the conversation context) which one applies, or ask
  the user if it truly cannot be deduced, and **repeat the call with
  `context=<slug>`**. That second call, besides searching, teaches the server
  to resolve this user's similar queries on its own in the future — that is why it
  matters to resolve it in the immediately following call and not leave it
  hanging.
- Use `type` to filter ("decision" for "why did we decide X?") and
  `expand=True` when you also want the memories related to the results.
  Careful: `related` are neighbors by relation, not search results — do not
  present them with the same confidence.
- **Memories come back compact** (search, related, timeline): a field that is
  not there is empty or at its default, so no `status` means active and no
  `confidence` means 0.8. Each carries one date: `effective_date` in the
  timeline; elsewhere `occurred_at` when the event's time was recorded,
  otherwise `created_at`.
- **An empty search ≠ license to invent.** Say that nothing is saved about
  it and, if applicable, offer to save it.

## Saving: `memory_remember`

Save when the user shares something with future value:

- **`semantic`** — stable facts and preferences: "I use Next.js on project
  X", "I prefer answers in Spanish".
- **`episodic`** — dated one-off events: "today the production server went
  down".
- **`procedural`** — how something is done: "deploys are done with `make
  deploy` from main".
- **`decision`** — a decision and its reason: "we chose Postgres because Mongo
  raised prices". Always save the why, not just the what.

Writing rules:

- `context` and `type` are **required**. If you don't know the context, call
  `memory_contexts` first and pick the one that fits best by its description.
  Create a new one with `memory_create_context` only if none truly applies —
  contexts exist to ISOLATE information that must not be mixed (the user's
  personal finances are not a client's finance project), not to collect
  redundant folders.
- Limits: `content` up to 20,000 characters and `title` up to 500; longer
  material belongs in a document.
- Write `content` in 1–3 self-contained sentences: someone without this
  conversation must be able to understand them. Convert relative dates
  ("yesterday", "last week") into absolute ones.
- Before saving something that sounds already known, search first: if an
  equivalent memory exists and the fact changed, it is `memory_update`, not a
  duplicate.
- **Do not save**: ephemeral details of the current conversation, things the
  repo/code already records, or secrets (passwords, API keys, tokens — the API
  rejects them; save a `secret://environment/name` reference if needed).
- If you saved something, tell the user in one line ("saved in `<context>`").
  The memory belongs to the user, not to you: no silent writes.

## Short-term memories

Save with `short_term=true` (7 days), `expires_in_days=N` or `expires_at` what only matters for a
while: a temporary state, an errand, this week's blocker. `expires_at` is an exact ISO 8601 moment
in the future with its time zone (`2027-01-06T18:00:00-06:00`), for when the user names a date or an
hour; give only one of the three. Preferences, decisions and lasting facts stay permanent. An expired
memory is hidden, not deleted: `memory_search(include_expired=true)` finds it, and
`memory_update(memory_id, permanent=true)` keeps it.

## Temporary contexts

A context can expire too, for something with an end: an event, a trip, a short engagement. Pass
`expires_in_days` or `expires_at` to `memory_create_context` or `memory_update_context`
(`permanent=true` removes it). From that moment it behaves as archived, with that date as its archive
date: its memories leave searches and lists and nothing can be added or edited, but nothing is
deleted. `memory_update_context(slug, archived=false)` brings it back as permanent. Only the creator
or an admin can change it, and do it only when the user asks or clearly says when it ends.

## Compacting a context: `memory_compact`

Only when the user asks to compact, condense or tidy a context's memories.

1. `memory_compact(context)` reads the active memories you may change, in batches (`after=next`).
2. Write the summaries: group by subject, keep every fact and decision (with its reason) that still
   holds, drop only what is obsolete or repeated, and leave alone what does not gain from it.
3. Preview with `memory_compact(context, summaries=[...])`, show the user before and after (which
   memories each summary replaces) and ask for confirmation.
4. Only then repeat with `apply=true`, and give them the `compaction_id`: `undo=<id>` reverts it.

Replaced memories are kept as superseded, not deleted. A summary cannot mix owners (`owner` in the
batch), and relations (`memory_link`) stay on the replaced memories.

## Updating, linking or forgetting: choose well

- **The fact changed** (new rate, new version, the plan changed) →
  `memory_update(memory_id, content)`. It creates the new version and marks
  the old one as superseded, keeping history. NEVER create a loose memory that
  competes with the old one in searches.
- **Two current memories are related** → `memory_link` with one of its 5
  relations: `caused_by` (decision→its cause), `part_of` (procedure→its
  project), `follows` (episode→its consequence), `contradicts` (real conflict
  with no clear supersession), `relates_to` (generic association, last
  resort). Golden pattern: when saving a `decision`, link it to its cause's
  memory if one exists.
- **It should no longer appear** → `memory_forget(memory_id)`: archives it
  (recoverable). `hard=True` deletes irreversibly — use it ONLY if the user
  explicitly asks (e.g. something sensitive was saved by mistake) and confirm
  with them first.
