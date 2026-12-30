# Versions and search of documents

What `cerebro-docs` does when a document changes and when someone searches.

## Versions

```diagram
Change :: Replace or edit a section
↓ one transaction, row locked
Copy :: Previous title and content; to document_versions
↓
Write :: New content; new search vector
```

A version is a full copy, not a difference. The history can be read; there is no endpoint that restores a version, so you restore by writing its content again. Deleting a document deletes its versions. Archiving only hides it from listings.

## Partial edits {#partial-edits}

A section goes from a heading to the next one of the same or a higher level. An edit can replace, append, insert before or after, or delete it. If the heading is repeated, the service refuses instead of guessing.

## Moved documents {#moved}

Changing the slug or the category leaves a row in `slug_redirects`, so the old address keeps working and says where the document is now. See [moved documents](/docs/concepts/moved-documents).

## Search

PostgreSQL full-text search over title and content, ignoring accents and with Spanish word stems. All the words must match. If nothing does, documents with at least half of the meaningful words are returned. Quotes, `-word` and `or` are respected as written. The search box of the portal also finds fragments of words.
