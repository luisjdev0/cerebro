# Documents and versions

A document is complete Markdown, stored as written and never summarized. It takes up to 1,000,000 characters, and its title up to 500.

## Address

Every document has an address made of its category and its slug, such as `ops/deploy-runbook`. The slug comes from the title unless you give one, and it is unique within its category. Saving a new document never overwrites an existing one.

## Reading and editing

A document can be read whole or one section at a time. For a long one, the assistant first gets the list of headings and then reads only the sections it needs.

It can be replaced whole, or edited by section: replace, append, insert before, insert after or delete the part under one heading. The heading has to be unique in the document.

## Versions

Every edit keeps the previous version. The history can be read in the portal, with `cerebro docs history`, or by the assistant. To go back, copy the old text into a new edit.

## Search

Documents are searched by their words, in the title and the text. Accents are ignored and Spanish word forms are matched.

## Archive or delete

Archiving takes a document out of lists and searches and can be undone at any time. Deleting is permanent and removes its history too.

See [categories](/docs/concepts/categories) and [moved documents](/docs/concepts/moved-documents).
