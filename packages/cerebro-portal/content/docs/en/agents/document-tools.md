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
| `docs_export_category` | Exports a category as a `.zip` and hands over the file or a link |
| `docs_import_category` | Imports that `.zip`, with `dry_run` to see first what would happen |

Renaming or deleting a category has no tool: use the portal or the command line.

## Export and import

The content of the `.zip` never passes through the model. What the tools answer depends on how you connect:

- **Local MCP server:** export writes the file on your computer and returns its path; import reads the `.zip` at the path it is given.
- **Remote connector (`/mcp`):** export returns a temporary download link, and import a temporary link to send the file to with `PUT`, for example with `curl`. The answer to the upload is the import report.

Each link works once, for 10 minutes, and does only what whoever asked for it could do: this is checked again when it is used, so it stops working if that token is revoked or the account deactivated. With a connector that signs in with OAuth, it also stops working if that session expires first. The link is the credential: do not share it. The rules are in [Export and import](/docs/concepts/categories#export-and-import).
