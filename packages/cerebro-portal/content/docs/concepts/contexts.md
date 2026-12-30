# Contexts and disambiguation

A context is a separate space for one project, client or area of your life, so that unrelated things do not mix.

## Contexts

A context has a fixed identifier (the slug), a name, a kind such as `project`, `domain`, `person` or `org`, and a description. The description helps to tell contexts apart, so it is worth writing.

Anyone who can see a context can add memories to it. Only the person who created it, or an administrator, can edit it. Only an administrator can delete it, and deleting one that holds memories deletes them too.

## Searching without naming a context

When a search does not say which context to look in, the server does a first broad search and scores the contexts found. It does not call a language model to do it.

- If one context clearly stands out, the search is narrowed to it.
- If none does, the answer is **ambiguous**: instead of mixing results, it returns a few candidate contexts with some evidence from each.

The assistant then picks from the conversation or asks you: "Is this about the online shop or the mobile app?"

## Learning from the answer

When the assistant repeats the search with the context you meant, the server remembers that choice and leans towards it for similar questions. What is learned from your answers is yours: it does not change how other people's searches are scoped.
