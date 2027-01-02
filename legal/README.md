# Legal pages of your instance

Some providers (Google, to publish an OAuth app) ask for a public home page and a privacy policy. Write
them here and the documentation site shows them, without sign-in, in a **Legal** section:

| File | Address | Spanish (optional) |
|---|---|---|
| `about.md` | `/docs/legal/about` | `about.es.md` |
| `privacy.md` | `/docs/legal/privacy` | `privacy.es.md` |

Start from the templates and fill in what is in `[brackets]`:

```bash
cp legal/about.example.md legal/about.md
cp legal/privacy.example.md legal/privacy.md
```

- Start each file with one `# Title`.
- The files are read as they are: no rebuild or restart after editing them.
- Their text is already in the HTML the server sends, so a reader without JavaScript (a provider's checker)
  sees it. This is done by the gateway: behind another web server only, the pages are drawn by the browser.
- A page without its file does not exist, and with neither file there is no Legal section.
- They are ignored by git. **They are public**: put in them only what anyone may read.
- The templates describe what cerebro does. Check them against how you run yours; they are not legal advice.
- To keep them elsewhere, set `CEREBRO_LEGAL_DIR` in `.env`.
