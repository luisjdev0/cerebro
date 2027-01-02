// The instance's own legal pages (about it, its privacy policy): Markdown files that the portal's server
// serves from a folder of the deployment, /legal-pages/<name>.md in English and <name>.<lang>.md beside
// it. A page without its file does not exist for the site.
import type { Lang } from '../lib/preferences';
import { LEGAL_PAGES } from './manifest';

type Get = (url: string) => Promise<Response>;

async function file(get: Get, url: string): Promise<string | null> {
  try {
    const response = await get(url);
    // A server without these files may answer with the app's own page (the dev server does).
    if (!response.ok || response.headers.get('content-type')?.includes('text/html')) return null;
    const text = await response.text();
    return text.trim() ? text : null;
  } catch {
    return null;
  }
}

/** The source of each legal page there is, by page id, in `lang` when it is written and in English if not. */
export async function loadLegal(lang: Lang, get: Get = (url) => fetch(url)): Promise<Record<string, string>> {
  const pages = await Promise.all(
    LEGAL_PAGES.map(async ({ id }) => {
      const base = `/legal-pages/${id.split('/')[1]}`;
      const text = (lang === 'en' ? null : await file(get, `${base}.${lang}.md`)) ?? (await file(get, `${base}.md`));
      return [id, text] as const;
    }),
  );
  return Object.fromEntries(pages.flatMap(([id, text]) => (text === null ? [] : [[id, text]])));
}
