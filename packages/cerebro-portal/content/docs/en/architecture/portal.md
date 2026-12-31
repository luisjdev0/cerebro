# Portal and documentation site {#portal}

`packages/cerebro-portal` is one Vite build with two pages: the web portal and this site. React, TypeScript, Tailwind, Ixchel components and the Tabdeck UI shell (packaged in `vendor/`). There is no server of its own.

## Build and delivery {#build}

```mermaid
flowchart LR
    a["index.html: src/main.tsx"] --> dist["dist: static files"]
    b["docs.html: src/docs/main.tsx"] --> dist
    dist --> nginx["nginx in the container"]
    nginx -->|"/docs and below"| docsite["docs.html"]
    nginx -->|"anything else"| spa["index.html"]
```

In development, a middleware of `vite.config.ts` does the same rewrite as `nginx.conf`, and `VITE_GATEWAY_URL` points `/api` to a running gateway.

## Security headers {#headers}

`nginx.conf` sends a `Content-Security-Policy` that only allows scripts, requests, fonts and images of the same origin (images also as `data:` and `blob:`, for the diagram export) and forbids framing, plus `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`. So there is no inline script, and a document's remote image is drawn as a link to it. A new external resource would be blocked.

## Portal layers {#layers}

| Folder | Role |
|---|---|
| `src/pages/` | One screen per panel |
| `src/components/` | Shell, tabs, side panels and editors |
| `src/lib/` | Logic without React where possible, each with its tests |
| `src/locales/` | The texts in English and Spanish |

`lib/api.ts` is the only HTTP layer and `lib/auth.tsx` holds the session: sign-in, expiry timer, and synchronization between browser tabs through the `storage` event.

## Shell and tabs {#shell}

`components/Shell.tsx` mounts the Tabdeck UI shell; only the active tab is mounted. The rules are pure functions in `lib/shell.ts`: which panels exist, which module each needs, which the user may see, and how a URL becomes tabs.

```mermaid
flowchart TD
    url["URL changes"] --> visit["visit: compute the new shell state"]
    visit --> tabs["Open or activate the tab"]
    tabs --> save["Save to localStorage cerebro.shell.USER"]
    tabs --> screen["Mount the screen of the active tab"]
```

The planner board and the sortable list of stages are Tabdeck UI components (`tabdeck-ui/board`). A project tab keeps its view, stage filter and open panel in memory.

Because inactive tabs unmount, unsaved text lives in `lib/drafts.ts`: maps in memory, never in storage, emptied at sign-out, with secrets held apart. Closing a tab with a draft, leaving the page or signing out asks first.

Theme and language are chosen as light, dark or system and English, Spanish or system (`lib/preferences.ts`). A small script, `public/theme.js`, applies the theme before the app loads.

## The documentation site {#docs-site}

- A page is `content/docs/<language>/<section>/<slug>.md`, listed in `src/docs/manifest.ts`. Pages of one language are loaded on demand.
- `src/docs/docs.test.ts` fails when the languages differ in pages or headings, or a link or anchor is broken.
- Diagrams are `mermaid` blocks. `Mermaid.tsx` loads the library only on pages that have one, themes it for light and dark, and lets you zoom and drag.
- The [API reference](/docs/api/overview) is generated in the browser from the OpenAPI document of each service, with the Spanish texts in `content/docs/es/api-reference.json`.
- The site uses no session and does not import the portal's API or screens.
