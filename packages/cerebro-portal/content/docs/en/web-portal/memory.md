# Memory screens

Read, correct and add what your assistants remember.

## Records

**Memory › Records** lists the memories you can see.

- **Search by meaning**: type what you are looking for. Results are ordered by relevance and do not need the same words.
- **Filters**: context, type and status. The list starts with active memories; you can also see the replaced and archived ones. The status filter is off while you search.
- **Expires**: the column says when a [short-term memory](/docs/concepts/memory) stops showing; it is empty for permanent ones.
- **New memory**: content, context and type, and optionally a title, an importance, the date it happened and an [expiry](#expiry).

## A memory

Selecting a record shows its content, importance, confidence, dates, source and related memories. Links between memories are shown here; they are created by an assistant through MCP.

**Edit** changes it. Changing the content creates a new version and keeps the previous one as replaced; changing only the title, type, importance or date edits it in place.

**Make permanent** removes the expiry of a short-term memory.

### Expiry {#expiry}

The forms of memories and contexts have an **Expiry** list: **Permanent**, **In 1 day**, **In 7 days**, **In 30 days** and **Other…**, which opens a calendar with the hour and minute, in your device's time zone. When you edit something that already expires, the list shows its date; leaving it as it is changes nothing.

**Forget** archives it: it stops appearing in searches but stays in the database.

## Contexts

**Memory › Contexts** shows each context with its kind and how many memories it holds. You can search them, filter by kind, and jump to the records of one. In the table view you can sort by the columns, **Weight** (the bar of active memories) included.

- **New context**: a name, an identifier that cannot change later, a kind, a description and an [expiry](#expiry) for a temporary one.
- **Edit**: the creator of the context or an administrator, its expiry included.
- **Delete**: administrators only. The portal tells you how many memories will be deleted with it.

**Archive** takes a context out of lists and searches, and it takes no new or changed memories; nothing is deleted. **Archived**, above the list, shows the archived ones with the date and **Restore**. Only the creator of the context or an administrator can archive or restore it. A [temporary context](/docs/concepts/contexts#temporary-contexts) that expired is listed here too, and restoring it makes it permanent.

The edit panel also lists the **Compactions** that can still be undone. Compacting is done by your assistant, not by the portal: ask it to “compact this context”. **View before and after** shows each summary and the memories it replaced, and **Undo** brings them back.

See [contexts and disambiguation](/docs/concepts/contexts).
