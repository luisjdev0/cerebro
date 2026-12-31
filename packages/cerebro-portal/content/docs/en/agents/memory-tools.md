# Memory tools

The `memory_*` tools, and `content_size`.

## Search and read

| Tool | What it does |
|---|---|
| `memory_search` | Searches by meaning and words. `query`, and optionally `context`, `type`, `limit` (5) and `expand`. `include_expired` adds [expired short-term memories](/docs/concepts/memory#short-term-memories) |
| `memory_related` | The memories linked to one, optionally by `relation` |
| `memory_timeline` | Events and decisions in order of date, by `context`, `from_date` and `to_date` |
| `memory_contexts` | Lists the contexts |
| `memory_stats` | Counts of memories by context and state |

When a search without a context is [ambiguous](/docs/concepts/contexts#searching-without-naming-a-context), the answer has candidates. Searching again with `context` also teaches the server your preference.

## Write

| Tool | What it does |
|---|---|
| `memory_remember` | Saves a memory: `content`, `context`, `type`, and optionally `title` and `importance`. `short_term` (7 days), `expires_in_days` or `expires_at` make it [expire](/docs/concepts/memory#short-term-memories) |
| `memory_update` | Changes content, title, type, importance, confidence or date. `permanent`, `expires_in_days` or `expires_at` change its expiry |
| `memory_forget` | Archives a memory. With `hard` it deletes it for good |
| `memory_link` | Links two memories: `caused_by`, `part_of`, `follows`, `contradicts` or `relates_to` |
| `memory_compact` | [Replaces many memories of a `context` with summaries](/docs/concepts/memory#compacting-a-context): read, preview, `apply`, `undo` |

## Contexts

| Tool | What it does |
|---|---|
| `memory_create_context` | Creates a context: `slug`, `name`, `kind` and optionally `description`, and `expires_in_days` or `expires_at` for a [temporary context](/docs/concepts/contexts#temporary-contexts) |
| `memory_update_context` | Changes name, kind, description or expiry (`expires_in_days`, `expires_at`, `permanent`); `archived` archives or restores it. Its creator or an administrator |
| `memory_delete_context` | Deletes a context. Administrators only; `force` is needed if it holds memories |

## content_size

`content_size` tells how big the memories, documents, flows and planner tasks are, in characters, without loading them. It takes `module` (`memory`, `docs`, `flows` or `planner`), `scope` (a context, category or project, which needs `module`) and `top`, how many of the largest documents and flows to list (10).
