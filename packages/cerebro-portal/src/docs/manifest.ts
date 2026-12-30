// What the documentation site has: its sections, their pages and the address of each. A page is the
// Markdown file content/docs/<section>/<slug>.md; docs.test.ts keeps this list and the files in step.

// A section id is a path segment under /docs, where the gateway also has the legacy alias of the docs
// API: none may be one of that API's top-level routes (health, stats, documents…).
export type SectionId = 'getting-started' | 'concepts' | 'web-portal' | 'agents' | 'cli' | 'api' | 'server';
export type GroupId = 'memory' | 'documents' | 'flows' | 'access';

export type Section = {
  id: SectionId;
  /** Pages in reading order. A section without pages and without `href` is not written yet. */
  groups: { id?: GroupId; slugs: string[] }[];
  /** A section that is only a link out of this site. */
  href?: string;
};

export const SECTIONS: Section[] = [
  { id: 'getting-started', groups: [{ slugs: ['what-is-cerebro', 'install', 'first-steps'] }] },
  {
    id: 'concepts',
    groups: [
      { id: 'memory', slugs: ['memory', 'memory-kinds', 'contexts'] },
      { id: 'documents', slugs: ['documents', 'categories', 'moved-documents'] },
      { id: 'flows', slugs: ['how-a-flow-runs', 'checkpoints', 'yaml-reference'] },
      { id: 'access', slugs: ['users-groups-tokens', 'roles'] },
    ],
  },
  { id: 'web-portal', groups: [] },
  { id: 'agents', groups: [] },
  { id: 'cli', groups: [] },
  { id: 'api', groups: [], href: '/api/' },
  { id: 'server', groups: [] },
];

export type Page = { id: string; section: SectionId; group?: GroupId };

/** Every page, in reading order: what "previous" and "next" walk. Its id is `<section>/<slug>`. */
export const PAGES: Page[] = SECTIONS.flatMap((section) =>
  section.groups.flatMap((group) => group.slugs.map((slug) => ({ id: `${section.id}/${slug}`, section: section.id, group: group.id }))),
);

export const pageById = (id: string): Page | undefined => PAGES.find((page) => page.id === id);
export const sectionById = (id: string): Section | undefined => SECTIONS.find((section) => section.id === id);
export const isSoon = (section: Section): boolean => !section.href && !section.groups.length;

export const HOME_URL = '/docs';
export const pageUrl = (id: string) => `${HOME_URL}/${id}`;

export type Route =
  | { kind: 'home' }
  | { kind: 'page'; page: Page }
  | { kind: 'section'; section: Section }
  | { kind: 'missing' };

/** What an address of the site shows. */
export function parsePath(pathname: string): Route {
  const [base, ...rest] = pathname.split('/').filter(Boolean);
  if (base !== 'docs') return { kind: 'missing' };
  if (!rest.length) return { kind: 'home' };
  const page = pageById(rest.join('/'));
  if (page) return { kind: 'page', page };
  const section = rest.length === 1 ? sectionById(rest[0]!) : undefined;
  return section && !isSoon(section) ? { kind: 'section', section } : { kind: 'missing' };
}
