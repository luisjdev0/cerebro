// The pages, read at build time from content/docs.
import { PAGES, type Page } from './manifest';
import { parts, titleOf, type Part } from './text';

const files = import.meta.glob<string>('../../content/docs/*/*.md', { query: '?raw', import: 'default', eager: true });

export const CONTENT: Record<string, string> = Object.fromEntries(
  Object.entries(files).map(([path, markdown]) => [path.replace(/^.*content\/docs\/|\.md$/g, ''), markdown]),
);

export const TITLES: Record<string, string> = Object.fromEntries(PAGES.map((page) => [page.id, titleOf(CONTENT[page.id] ?? '')]));

/** What the search looks into: the text under every heading of every page. */
export const SEARCHABLE: { page: Page; part: Part }[] = PAGES.flatMap((page) => parts(CONTENT[page.id] ?? '').map((part) => ({ page, part })));
