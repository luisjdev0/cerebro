# The portal and this site

`packages/cerebro-portal` is one build with two pages: the web portal and this documentation.

## Stack

React, TypeScript, Vite and Tailwind. The screens use Ixchel components and the Tabdeck UI shell (tabs, sidebar and search), which is included as a packaged file in `vendor/`. nginx serves the result as static files.

```diagram
Build :: index.html; web portal | docs.html; documentation
↓
nginx :: Static files; /docs is docs.html, the rest is the portal
↓
Browser :: /api/...; same origin, bearer token
```

The portal has no server of its own. It signs in against `cerebro-auth`, keeps the session token in the browser and calls the APIs like any client. In development, `VITE_GATEWAY_URL` points it to a running gateway.

## The documentation site {#docs-site}

It is public and uses no session.

- Pages are Markdown files, one per language, in `content/docs/en/` and `content/docs/es/`. The list and order of pages is `src/docs/manifest.ts`.
- A test fails when a page is missing in a language, the headings differ or a link is broken.
- The diagrams are text blocks that the site draws itself, so their words are translated with the page.
- The [API reference](/docs/api/overview) is made in the browser from the OpenAPI document of each service. A token is used only if you type one to try a call.
