// The pages, read at build time from content/docs/<language> and loaded when a language is first shown.
import { useEffect, useState } from 'react';
import type { Lang } from '../lib/preferences';
import { loadLegal } from './legal';
import { LEGAL_PAGES, PAGES, type Page } from './manifest';
import { readPage, type Part } from './text';

export type Content = {
  /** Markdown of each page by its id, without the `{#anchor}` marks of the headings. */
  markdown: Record<string, string>;
  /** The anchor of each heading of a page, in order. They are the same in every language. */
  anchors: Record<string, string[]>;
  titles: Record<string, string>;
  /** What the search looks into: the text under every heading of every page. */
  searchable: { page: Page; part: Part }[];
};

export const EMPTY_CONTENT: Content = { markdown: {}, anchors: {}, titles: {}, searchable: [] };

/** Makes a language's content out of its files, keyed by path, and the instance's legal pages, keyed by id. */
export function readContent(files: Record<string, string>, legal: Record<string, string> = {}): Content {
  const pages = Object.fromEntries([
    ...Object.entries(files).map(([path, source]) => [path.replace(/^.*content\/docs\/[a-z]+\/|\.md$/g, ''), readPage(source)] as const),
    ...Object.entries(legal).map(([id, source]) => [id, readPage(source)] as const),
  ]);
  return {
    markdown: Object.fromEntries(Object.entries(pages).map(([id, page]) => [id, page.markdown])),
    anchors: Object.fromEntries(Object.entries(pages).map(([id, page]) => [id, page.parts.map((part) => part.id)])),
    titles: Object.fromEntries(Object.entries(pages).map(([id, page]) => [id, page.parts.find((part) => part.level === 1)?.heading ?? ''])),
    searchable: [...PAGES, ...LEGAL_PAGES].flatMap((page) => (pages[page.id]?.parts ?? []).map((part) => ({ page, part }))),
  };
}

const files: Record<Lang, () => Promise<{ default: Record<string, string> }>> = {
  en: () => import('./content.en'),
  es: () => import('./content.es'),
};
const loaded = new Map<Lang, Content>();

export async function loadContent(lang: Lang): Promise<Content> {
  const found = loaded.get(lang);
  if (found) return found;
  const [built, legal] = await Promise.all([files[lang](), loadLegal(lang)]);
  const content = readContent(built.default, legal);
  loaded.set(lang, content);
  return content;
}

/** The content of a language. While it is on its way, what was on screen stays. */
export function useContent(lang: Lang): Content {
  const [last, setLast] = useState(() => loaded.get(lang) ?? EMPTY_CONTENT);
  useEffect(() => {
    let cancelled = false;
    loadContent(lang).then(
      (content) => !cancelled && setLast(content),
      () => undefined, // unreachable server: the page stays in the language it had
    );
    return () => {
      cancelled = true;
    };
  }, [lang]);
  return loaded.get(lang) ?? last;
}
