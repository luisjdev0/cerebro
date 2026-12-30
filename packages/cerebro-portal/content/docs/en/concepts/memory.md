# What a memory is

A short, self-contained statement worth keeping: a fact, a preference, a decision or an event.

A memory is one to three sentences that make sense on their own. It is not a transcript and not a document. The assistant writes it from what you said, turning relative dates such as "yesterday" into real ones. It takes up to 20,000 characters, and its title up to 500.

## What it carries

| Field | Meaning |
|---|---|
| Content | The statement itself |
| Title | A short name, taken from the content when not given |
| Context | The [context](/docs/concepts/contexts) it belongs to. Every memory has exactly one |
| Type | One of [the four kinds](/docs/concepts/memory-kinds) |
| Importance | From 0 to 1; 0.5 when not given |
| Occurred at | When the event happened, if it has a date |

## How it is found

Search combines meaning and words: a vector search and a full-text search run separately and their rankings are merged. A question does not need the same words as the memory.

## When something changes

Changing the content of a memory does not overwrite it. A new memory is created and the old one is marked as superseded: the history stays, and searches leave the old version out. Changing only the title, type, importance or date edits it in place.

## Forgetting

Forgetting archives the memory, so it no longer appears in searches. A permanent deletion is a separate request, for something that should never have been saved.

## Links between memories

Two memories can be linked as `relates_to`, `caused_by`, `part_of`, `contradicts` or `follows`. A decision can lead to the event that caused it, for instance.

## Secrets

Content that looks like a password, a key or a token is rejected. Save a reference such as `secret://production/database` and keep the value elsewhere.
