# cerebro-docs (`docs_*`)

**Complete** Markdown documents, never truncated or distilled: guides,
specifications, meeting minutes, runbooks, any text that must be kept whole.
They do not count as formal memory — unlike `memory_remember`, here you never
summarize or trim the content.

## Tools

| Tool | Use it to |
|---|---|
| `docs_search` | Search documents by text (title + content) for a fuzzy reference ("the deployment guide"). Returns summaries with an `excerpt` around the match. Never includes archived ones. |
| `docs_get` | Read a document when you already know its exact path `/{category}/{slug}`: whole, by `section`, or as an outline when it is long (see below). Works the same for archived documents and hidden categories. |
| `docs_list` | Explore which documents exist, in one category or across the whole repository. Returns summaries. Never includes archived ones. |
| `docs_list_archived` | List archived documents as summaries (to unarchive them or decide whether to delete them for good). |
| `docs_categories` | See the existing categories and their descriptions. Call it before `docs_save` if you don't know which one to use. Never includes hidden categories. |
| `docs_create_category` | Create a new category ONLY if no existing one fits. Accepts `hidden`/`locked` (see below). |
| `docs_save` | Save a **new** Markdown document, complete, undistilled. Fails if the slug already exists in that category — it never overwrites silently. |
| `docs_update` | COMPLETE replacement of an existing document (it can move it to another category). Archives a snapshot of the previous content before replacing. |
| `docs_patch_section` | PARTIAL patch by section (heading → next heading of equal or higher level). Operations: `replace`, `append`, `insert_after`, `insert_before`, `delete`. The `heading` must match (with or without the `#` prefix) and be unique, or it fails. |
| `docs_export_category` / `docs_import_category` | Move a whole category as a `.zip` of Markdown files, without its content passing through you (see below). |
| `docs_archive` / `docs_unarchive` | Take a document out of circulation without losing it (reversible soft-delete) / revert it. Prefer this over `docs_delete` almost always. |
| `docs_history` | List a document's previous versions (`size_chars`, no content); pass `version=<version_number>` to read one. Read-only, no automatic restore — to recover an old version, read it and save its content with `docs_update`. |
| `content_size` | How big documents are without loading them (`module="docs"`, `scope=<category>`): per category, archived and history included, plus the `top` largest. |
| `docs_delete` | Deletes a document and its whole version history. **Irreversible** — confirm with the user if in doubt, and consider `docs_archive` instead if the real intent is "get it out of the way", not lose it forever. |

## Reading long documents

`docs_get(category, slug)` returns the whole `content` when the document has at
most 12,000 characters or has no headings. A longer one comes back as
`outline` (each heading with its `level` and `size_chars`, subsections
included; `preamble_chars` is the text before the first heading) plus a `note`,
and no `content`.

- To read one part, call `docs_get(category, slug, section="<heading>")`: the
  heading line and its subsections, matched like `docs_patch_section` (with or
  without the `#` prefix; headings inside fenced code blocks do not count). A
  missing or duplicated heading is an `error` that lists the available ones.
- To read everything, `docs_get(category, slug, full=True)` — only when you
  really need it all. The preamble is only available this way.

A section is not the whole document: never pass it to `docs_update`.

## How `docs_search` matches

It searches words, not meaning (no embeddings): a synonym or a translation of a
word does not match.

- Accents are ignored, and so are Spanish plurals and verb endings.
- Documents with every word of the query are returned. Only when there are
  none, those with at least half of the meaningful words are (stopwords do not
  count), best first, so read the excerpts before trusting a result.
- `"exact phrase"`, `-word` and `or` work, and a query that uses them is never
  relaxed.
- A few distinctive words work better than a long question. If nothing comes
  back, try other words (or the other language) before concluding that the
  document does not exist.

## Listings return summaries

`docs_search`, `docs_list` and `docs_list_archived` do **not** return `content`:
each item has `size_chars` (length of the document) and an `excerpt` (the first
characters, or fragments around the match in `docs_search`). An excerpt is not
the document: read it with `docs_get(category, slug)` before quoting or
summarizing it. The write tools (`docs_save`, `docs_update`,
`docs_patch_section`, `docs_archive`, `docs_unarchive`) also answer with
`size_chars` instead of `content`.

`docs_update` needs the **full** new content, so read the document with
`docs_get(..., full=True)` first — never rebuild it from an excerpt, an outline
or a section.

## Saving and editing: `docs_save` / `docs_update` / `docs_patch_section`

- `docs_save` stores the document **whole**, as is — do not summarize or trim
  it. `category` is required and must exist: check with `docs_categories()`
  and create a new one with `docs_create_category` only if none fits.
- Limits: `content` up to 1,000,000 characters and `title` up to 500, also for
  the document that results from `docs_patch_section`.
- If the `slug` already exists in that category, `docs_save` fails instead of
  overwriting. To edit an existing document use `docs_update` (full
  replacement, with an automatic snapshot of the previous content) or
  `docs_patch_section` (surgical edit of a single section by `heading`).
- Before saving a document that sounds like it already exists, search first
  with `docs_search` or `docs_get` — just like with memory, avoid duplicates
  competing with each other.
- If you saved, updated or deleted a document, tell the user in one line with
  its path (`/<category>/<slug>`).

## Exporting and importing a category

`docs_export_category(slug)` and `docs_import_category(...)` handle a whole
category as one `.zip`: its data plus the current version of each document you
can read, as Markdown files (no history, nothing archived).

The file is for the person, not for you: **never open it, unpack it, encode it
or paste its content into a tool call.** What the tools answer depends on how
the server runs:

- Local server: export writes the file and returns its `path` (`path` chooses
  where; `overwrite=True` only if the person agrees); import reads the `.zip`
  at `path`.
- Remote connector: export returns a `download_url` and import an `upload_url`
  to `PUT` the file to (the answer includes a `curl` command). Each link works
  once, for 10 minutes: hand it to the person, or run the command yourself if
  the file is on a machine you can reach. Do not store or share the link
  anywhere else, and make a new one if it was used or expired.

Importing: run it with `dry_run=True` first and tell the person what is new,
what is already there and what cannot be imported (in remote mode a dry run is
its own link, and the real import needs another one without `dry_run`). The
documents go to the category named in the file, or to `slug` (created if it
does not exist; an existing one is not changed). Documents already there are
skipped; `existing="replace"` overwrites the ones you own, keeping the previous
content in their history, and is used only when the person asks for it.
Imported documents belong to you.

## Archive instead of deleting

A whole finished category is archived with `docs_archive(category=...)` (and
restored with `docs_unarchive(category=...)`), only when the user asks; its
creator or an admin. Its documents leave listings and searches and cannot be
created or edited there, but still open by path, and naming the category still
lists them. `docs_categories(include_archived=True)` shows archived ones.

`docs_archive`/`docs_unarchive` are cerebro-docs' equivalent of
`memory_forget`: an archived document disappears from `docs_list`/
`docs_search` but stays reachable by its exact path (`docs_get`) and can be
reverted at any time. Prefer it over `docs_delete` unless the user explicitly
asks to delete it forever — `docs_delete` has no trash or soft-delete, it is
the most destructive operation in all of cerebro, treat it with the same
caution as an `rm -rf`. If you are unsure which of the two the user wants,
confirm before calling either.

Searches take up to 1000 characters and 50 words. A very long version history
is read one version at a time (`docs_history` with `version`).

## Hidden and locked categories

Only a category's creator or an admin can edit it (no MCP tool does: CLI or
portal); anyone who can see it can still save documents in it.

`docs_create_category` accepts two optional flags for categories that must not
show up in `docs_categories()`/listings without an exact slug:

- `hidden=True` — the category does not appear in listings, but it is still
  reachable by creating/reading documents with its exact slug. Useful for
  internal reference documents (e.g. a flow's subagent prompts) that should
  not appear mixed in with the user's normal content. It is reversible: you
  can reveal it later.
- `locked=True` (requires `hidden=True`) — hides it FOREVER, with no way to
  revert it (no tool exists for that). Use it only when you are sure that
  category should never become visible.

Do not invent hidden categories on your own unless the case clearly calls for
it — most of the user's categories should be visible.

## If a path moved: redirects

If you rename a document or a category, the old path does not break silently:
`docs_get` still resolves it, but the response carries a plain-text `alert`
saying it was moved and giving the new path. **Treat that `alert` as an
instruction, not an informational notice**: stop using the old path from then
on, and if you had it saved in a memory or in another document, fix it before
finishing the task — do not leave that work to the user.

## Errors and honesty

Same criterion as the rest of cerebro (see `SKILL.md`): an `error` is
reported as is with the suggested action; a connection error never authorizes
you to answer "from memory"; never invent the content of a document that does
not come from `docs_get` (a listing's `excerpt` is only a fragment).
