# Documents schema {#data-documents}

Owned by `cerebro-docs`. Migrations: `packages/cerebro-docs/db/migrations/` (`001` to `008`), applied by `cerebro_docs.db.apply_migrations`. `004_search.sql` creates the `unaccent` extension and the text search configuration `cerebro_docs.search` (`simple` plus accent folding and Spanish stemming) that the search vector and the queries use.

## Diagram {#diagram}

```mermaid
erDiagram
  categories ||--o{ documents : "contains"
  documents ||--o{ document_versions : "previous states"
  documents ||--o{ slug_redirects : "old addresses"
  categories |o..o{ document_versions : "category_id, no FK"
  categories {
    uuid id PK
    text slug UK
    text name
    text description
    timestamptz created_at
    timestamptz updated_at
    boolean hidden
    boolean locked
    uuid created_by_user_id
    timestamptz archived_at
    text project_slug UK
  }
  documents {
    uuid id PK
    uuid category_id FK
    text slug
    text title
    text content
    text created_by
    timestamptz created_at
    timestamptz updated_at
    text status
    uuid owner_user_id
    tsvector search_vector
  }
  document_versions {
    uuid id PK
    uuid document_id FK
    text content
    text title
    uuid category_id
    integer version_number
    timestamptz created_at
  }
  slug_redirects {
    uuid id PK
    text old_category
    text old_slug
    uuid document_id FK
    timestamptz created_at
  }
  transfer_links {
    text token_hash PK
    text caller_hash
    text action
    jsonb params
    timestamptz expires_at
    timestamptz created_at
  }
```

Every schema also has `schema_migrations` (below). The diagram leaves it and unused tables out. Solid lines are foreign keys; dotted lines are references the application keeps without one.

## Tables {#tables}

### `cerebro_docs.categories` {#categories}

The first level of a document's address.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `slug` | `text` | no | none | First segment of the address; also what token and group scopes name. |
| `name` | `text` | no | none | Display name. |
| `description` | `text` | yes | none | What goes in it. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change. |
| `hidden` | `boolean` | no | `false` | Left out of the general listings and searches; still reachable by its path. |
| `locked` | `boolean` | no | `false` | A locked category can never be revealed: `hidden=false` answers 409. The API has no way to set it. |
| `created_by_user_id` | `uuid` | yes | none | Creator (no FK). Only they or an admin change the category. |
| `archived_at` | `timestamptz` | yes | none | Set when the category is archived; NULL = not. |
| `project_slug` | `text` | yes | none | Planner project that owns it (no FK); NULL = none. Whoever can use that project has full access inside. |

**Constraints and indexes.**

- `UNIQUE (slug)`. `categories_project_slug_idx`, unique on `project_slug` when set. `categories_locked_requires_hidden`: `NOT locked OR hidden`.

**Lifecycle.** Renaming the slug records a redirect for each of its documents. Deleting is for admins and cascades to documents, versions and redirects. Archiving (`/categories/{slug}/archive`) sets `archived_at`: the category and its documents leave listings and search, and nothing is created or edited in it.

**Code.** `api.py` (`create_category`, `update_category`, `delete_category`, `list_categories`).

### `cerebro_docs.documents` {#documents}

The current state of a Markdown document, stored whole.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key; edits use it, so it survives moves. |
| `category_id` | `uuid` | no | none | Category. |
| `slug` | `text` | no | none | Second segment of the address, unique in its category; `slugify(title)` by default. |
| `title` | `text` | no | none | Title. Writes take up to 500 characters. |
| `content` | `text` | no | none | The Markdown. Credentials are not filtered here, on purpose. Writes take up to 1,000,000 characters (checked by the API). |
| `created_by` | `text` | yes | none | Name recorded as author (the user's name, or the token's). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `updated_at` | `timestamptz` | no | `now()` | Last change of content or status; default order of listings. |
| `status` | `text` | no | `'active'` | `active` or `archived`. |
| `owner_user_id` | `uuid` | yes | none | Owner (no FK); NULL = only unrestricted callers, or a shared category. |
| `search_vector` | `tsvector` | yes | generated | Generated and stored: `to_tsvector('cerebro_docs.search', title \|\| ' ' \|\| content)`. The application never writes it. |

**Constraints and indexes.**

- `UNIQUE (category_id, slug)` is the address (409 on collision). `documents_status_check`. `category_id` is `ON DELETE CASCADE`.
- `documents_search_vector_idx` (GIN) for search; `documents_updated_at_idx` for the default order; `documents_category_id_idx` for a category's listing; `documents_archived_idx`, partial on `status = 'archived'`, for the archive.

**Lifecycle.** `active` ⇄ `archived` with the archive and unarchive endpoints (no version is saved). `DELETE` removes the row with its versions and redirects. Each content edit locks the row `FOR UPDATE`.

**Code.** `api.py` (`create_document`, `replace_document`, `patch_document_section`, `_set_document_status`, `delete_document`, `_query_documents`, `browse_documents`).

### `cerebro_docs.document_versions` {#document_versions}

The state a document had before each change: full copies, not differences.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `document_id` | `uuid` | no | none | The document. |
| `content` | `text` | no | none | Previous content. |
| `title` | `text` | no | none | Previous title. |
| `category_id` | `uuid` | no | none | Category at that moment (no FK). It limits what a reader of a shared category sees. |
| `version_number` | `integer` | no | none | 1, 2, 3… per document (`MAX + 1` under the row lock). |
| `created_at` | `timestamptz` | no | `now()` | When it was replaced. |

**Constraints and indexes.**

- `UNIQUE (document_id, version_number)`; `ON DELETE CASCADE` from `documents`; `document_versions_document_id_idx` for the history.

**Lifecycle.** Append only. No endpoint restores a version; you write its content again.

**Code.** Written by `replace_document` and `patch_document_section`; read by `get_document_versions`.

### `cerebro_docs.slug_redirects` {#slug_redirects}

Old addresses of moved documents.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `old_category` | `text` | no | none | Category slug in the old address (text, so it survives renames). |
| `old_slug` | `text` | no | none | Document slug in the old address. |
| `document_id` | `uuid` | no | none | The document it leads to; redirects point to the document, not to another address, so chains cannot form. |
| `created_at` | `timestamptz` | no | `now()` | When it was (last) pointed there. |

**Constraints and indexes.**

- `UNIQUE (old_category, old_slug)`; `ON DELETE CASCADE` from `documents`.

**Lifecycle.** Upserted when a document changes slug or category. A redirect that leads to someone else's document is not taken over. A real document at that address wins over the redirect.

**Code.** `replace_document`, `update_category`; read by `get_document`.

### `cerebro_docs.transfer_links` {#transfer_links}

Temporary links to export or import a category without the token of whoever asks for them.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `token_hash` | `text` | no | none | Hash of the link's secret; the secret is not stored. Primary key. |
| `caller_hash` | `text` | no | none | Hash of the token that asked for the link; resolved again when it is used. |
| `action` | `text` | no | none | `export` or `import`. |
| `params` | `jsonb` | no | none | Options fixed when the link was made. |
| `expires_at` | `timestamptz` | no | none | When it stops working (10 minutes later). |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |

**Constraints and indexes.**

- `PRIMARY KEY (token_hash)`; `CHECK` on `action`.

**Lifecycle.** The row is deleted when the link is used (it works once). Expired ones are deleted when another is made.

**Code.** `links.py`.

### `cerebro_docs.api_tokens` {#api_tokens}

Legacy table from before unified authentication. Nothing reads or writes it.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Primary key. |
| `token_hash` | `text` | no | none | Hash of the old token. |
| `name` | `text` | no | none | Its name. |
| `scopes` | `text[]` | no | none | `read`, `write`, `admin`. |
| `allowed_categories` | `text[]` | yes | none | Old category limit. |
| `created_at` | `timestamptz` | no | `now()` | Creation time. |
| `revoked_at` | `timestamptz` | yes | none | Revocation time. |

**Constraints and indexes.**

- `CHECK` on `scopes`; `UNIQUE (token_hash)`; `api_tokens_active_name_idx`, `api_tokens_token_hash_active_idx`.

**Lifecycle.** Frozen.

**Code.** None.

### `cerebro_docs.schema_migrations` {#schema_migrations}

Which migration files were applied. The service reads it at start and runs the missing ones, each in its own transaction.

| Column | Type | Null | Default | Meaning |
|---|---|---|---|---|
| `version` | `text` | no | none | File name, such as `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | When it ran. |
