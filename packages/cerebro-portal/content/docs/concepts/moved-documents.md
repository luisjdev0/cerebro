# Moved documents

Changing the slug or category of a document does not break its old address.

## What happens

When a document is moved, or its category is renamed, the old address is remembered. Reading it returns the document from where it is now, and says so.

The assistant receives a notice like this one:

```
NOTICE: the path 'guides/deploy' you asked for no longer exists -- this document was moved to 'ops/deploy-runbook'.
```

It is told to use the new address from then on, and to correct the old one wherever it had saved it, in a memory or another document.

## When the old address is reused

A real document always wins over a redirect. If a new document takes the old address, reading it returns the new one.

## What you need to do

Nothing, except use the new address.
