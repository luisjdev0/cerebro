# Categories: archived, hidden, locked

Every document lives in one category. Categories can be hidden and locked; documents can be archived.

## Categories

A category has a slug, a name and a description. Anyone allowed to use it can add documents. Only its creator or an administrator can rename or edit it, and only an administrator can delete it.

## Export and import

A category, of documents or of flows, can be taken out as one `.zip` and put into this or another instance. It holds `category.json` (the category's slug, name, description and visibility, and the list of items) and one Markdown file per document, or one YAML file per flow, so it can be read without cerebro. Only the current version of each item is there: no history, no archived items and no runs. A document the category refers to in another category is not included.

- **Export** takes what you can read.
- **Import** needs permission to write in the target category. The items go to the category with the identifier in the file, or the one you give; if it does not exist it is created, and an existing one is not changed. What is imported belongs to you.
- Items the category already has are **skipped**, or **replaced** if you ask for it and they are yours (or you are an administrator). A replaced document keeps its previous content in the history; a replaced flow gets a new version.
- A flow keeps its number and takes the code prefix of the target category. A code that belongs to a flow in another category is reported and not imported.
- What cannot be imported is listed with its reason, and the rest is saved together.

The file can be at most 15 MB, with up to 2,000 documents (4 MB each, 50 MB in all) or 500 flows (1 MB each, 10 MB in all).

## Archived documents

An archived document leaves lists and searches but can still be opened by its address, and unarchived at any time.

## Archived categories and flows

A whole category, of documents or of flows, can be archived, and so can a single flow. What is archived leaves lists, searches and statistics, and cannot be created or edited, but it still opens by its address, and naming the category still shows what is in it. An archived flow cannot start new runs; runs already in progress can be finished or aborted. A category is archived and restored by its creator or an administrator, a single flow by whoever can edit it.

## Hidden categories

A hidden category is left out of the list of categories and of general searches. Its documents can still be opened by someone who knows the exact address and is allowed to. It is meant for supporting material, such as prompts that a flow refers to.

The portal lists hidden categories when you filter for them, and they can be shown again.

## Locked categories

A locked category is a hidden category that can never be shown again. It can only be locked when it is created, and there is no way to undo it.

> Hiding is not access control. To keep someone out of a category, limit the categories their [token or group](/docs/concepts/users-groups-tokens) can use.
