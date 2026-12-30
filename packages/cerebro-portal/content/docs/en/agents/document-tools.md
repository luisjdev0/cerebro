# Document tools

The `docs_*` tools.

## Find and read

| Tool | What it does |
|---|---|
| `docs_search` | Searches titles and text, optionally in one `category` |
| `docs_get` | Reads a document by `category` and `slug`, whole or one `section` |
| `docs_list` | Lists documents |
| `docs_list_archived` | Lists archived documents |
| `docs_history` | The versions of a document, or the content of one `version` |
| `docs_categories` | Lists the categories |

For a long document, over 12,000 characters, `docs_get` returns the list of headings first. The assistant then asks for the sections it needs, or sets `full` to get everything. If the document has [moved](/docs/concepts/moved-documents), the answer says so.

## Write

| Tool | What it does |
|---|---|
| `docs_save` | Creates a document: `title`, `content`, `category` and optionally `slug` |
| `docs_update` | Replaces a whole document |
| `docs_patch_section` | Edits the part under one `heading`: `replace`, `append`, `insert_after`, `insert_before` or `delete` |
| `docs_archive` | Takes a document, or a whole `category`, out of lists and searches |
| `docs_unarchive` | Brings it back |
| `docs_delete` | Deletes it with its history. Cannot be undone |
| `docs_create_category` | Creates a category, optionally `hidden` or `locked` |

Renaming or deleting a category has no tool: use the portal or the command line.
