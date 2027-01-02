# Document screens

Write, import, read and edit documents and their categories.

## Categories

**Documents › Categories** shows each category with its number of documents. Filter by all, visible or hidden. In the table view it sorts by its columns, **Weight** included.

A new category has a name, an identifier that cannot change later, a description and the option **Hidden from normal lists**. The creator or an administrator can edit it, and only an administrator can delete it, together with its documents. A [locked category](/docs/concepts/categories#locked-categories) cannot be created from the portal.

**Archive** takes a category and its documents out of lists and searches, and it takes no new or changed documents. **Archived**, above the list, shows the archived ones with the date and **Restore**. Only its creator or an administrator can do either.

## Export and import a category

In a category's panel, **Export** downloads its `.zip`. **Import**, next to **New category**, opens a panel: choose the `.zip`, see which documents are new, which are already there and which cannot be imported, change the name or identifier if you want (an identifier that exists adds to that category), choose to skip or replace what is already there, and confirm. Nothing changes until you do. See [what the file holds and who can import it](/docs/concepts/categories#export-and-import).

## The document list

**Documents › Documents** has a search box and filters by category and by status: active, archived or any. Selecting a document opens it in its own tab.

## New document

**New document** opens a panel where you can write in Markdown, with a preview. **Open in a tab** continues in a full tab, keeping what you typed.

You can also drop files, `.md` or `.txt`, of up to 2 MB each:

- One file fills the form, so you can check it before creating it.
- Several files are imported as a batch into one category. The title is the first `# heading` or the file name, and the identifier comes from the file name. Choose whether to skip or update the ones that already exist.

## Reading and editing

A document tab shows the text as a **Preview** or as **Markdown**, with buttons to copy or download it. At the side are its table of contents, its details and its versions; selecting an old version shows it.

The portal loads nothing from other sites: an image with a remote address is shown as a link to it.

**Edit** changes the title, category and content, and saves a new version. Changing the category [moves the document](/docs/concepts/moved-documents).

**Archive** takes it out of lists and searches, and **Restore** brings it back. **Delete** removes it with its whole history and cannot be undone.
