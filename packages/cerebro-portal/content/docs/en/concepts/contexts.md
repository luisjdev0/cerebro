# Contexts and disambiguation

A context is a separate space for one project, client or area of your life, so that unrelated things do not mix.

## Contexts

A context has a fixed identifier (the slug), a name, a kind such as `project`, `domain`, `person` or `org`, and a description. The description helps to tell contexts apart, so it is worth writing.

Anyone who can see a context can add memories to it. Only the person who created it, or an administrator, can edit it. Only an administrator can delete it, and deleting one that holds memories deletes them too.

## Archiving a context

A finished project's context can be archived instead of deleted. It leaves the list, the searches that do not name it, the timeline and the statistics, and nothing new can be saved or changed in it. Nothing is lost: naming it in a search still returns its memories, and it can be restored at any time. Only its creator or an administrator can archive or restore it.

## Temporary contexts

A context for something with an end, such as an event or a short engagement, can be given an expiry: a number of days, or an exact date and time. From that moment it behaves as archived, with that date as its archive date. Nothing is deleted and nothing has to run at that hour.

Restoring an expired context makes it permanent. Only its creator or an administrator can set or change its expiry.

## Searching without naming a context

When a search does not say which context to look in, the server does a first broad search and scores the contexts found. It does not call a language model to do it.

- If one context clearly stands out, the search is narrowed to it.
- If none does, the answer is **ambiguous**: instead of mixing results, it returns a few candidate contexts with some evidence from each.

The assistant then picks from the conversation or asks you: "Is this about the online shop or the mobile app?"

## Learning from the answer

When the assistant repeats the search with the context you meant, the server remembers that choice and leans towards it for similar questions. What is learned from your answers is yours: it does not change how other people's searches are scoped.
