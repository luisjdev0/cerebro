# Documents {#documents}

How `cerebro-docs` stores, edits, versions and searches Markdown documents. Code: `api.py`, `sections.py`, `slugs.py`. Tables: [documents data model](/docs/architecture/data-documents).

## Identity and addresses {#addresses}

A document is addressed by category slug and document slug. `slugify` (`slugs.py`) normalizes a title to ASCII, with `documento` as fallback. When a change moves a document (new slug or category), the old address is stored as a redirect. `GET` follows it and returns `redirected_from`. A redirect is never written over an address that belongs to someone else. Renaming a category registers redirects for all of its documents.

## Editing by section {#sections}

Parsing headings takes time linear in the size of the document. A document takes up to 1,000,000 characters and a title up to 500, on create, replace and section patch (the resulting document). One stored document can always be read; a full listing or version history of more than one item stops at 5,000,000 characters of content (413: use `view=summary`, a smaller `limit` or `version`). A search takes up to 1000 characters and 50 words, and 10 seconds of database time (503).

`PATCH` changes one section without sending the whole document. `apply_section_patch` (`sections.py`) reads the Markdown headings of levels 1 to 6, ignoring fenced code. A section runs until the next heading of the same or a higher level.

| Operation | Effect |
|---|---|
| `replace` | Replaces the body of the section |
| `append` | Adds at its end |
| `insert_after`, `insert_before` | Adds a new section next to it |
| `delete` | Removes it |

A heading that matches more than one section is 409, one that matches none is 404 unless `create_if_missing` is set. Reading can also be partial: `view=outline` returns the headings and `section=` returns one of them.

## Versions {#versions}

```mermaid
sequenceDiagram
    participant C as Client
    participant D as cerebro-docs
    participant P as PostgreSQL
    C->>D: PATCH or PUT a document
    D->>P: BEGIN
    D->>P: SELECT the document FOR UPDATE
    D->>P: INSERT previous content into document_versions
    D->>P: UPDATE documents
    D->>P: upsert redirect if it moved
    D->>P: COMMIT
    D-->>C: new document
```

The row lock makes concurrent edits queue, so no version is lost. The version number is the highest plus one. Archive and unarchive create no version, and a hard delete removes the history. There is no restore endpoint: restoring means writing the old content again.

## Search {#search}

The text search configuration `cerebro_docs.search` combines `simple`, `unaccent` and Spanish stemming. `add_search_filter` first tries `websearch_to_tsquery`, which understands quotes, `-word` and `or`.

```mermaid
flowchart TD
    q["Query"] --> strict["websearch_to_tsquery"]
    strict --> hit{"Visible matches, or operators used?"}
    hit -->|"yes"| rank["Rank with ts_rank"]
    hit -->|"no"| relax["OR of the words, at least half must match"]
    relax --> rank
    rank --> out["Summary with highlighted fragments"]
```

The relaxed pass drops Spanish and English stop words. `view=summary` returns fragments made with `ts_headline`, or the first 240 characters. The portal's browse also matches fragments of words with `ILIKE` without accents, and gives weight to matches in the title.

## Categories and visibility {#categories}

Documents live in a category, which can be hidden from the ordinary listing. A locked category cannot be unhidden (409). Only its creator or an admin modifies it, and deleting one with its documents is for admins. Access by category and owner is described in [authorization](/docs/architecture/authorization). Unlike memory, documents do not reject text that looks like a credential: do not paste secrets into them.
