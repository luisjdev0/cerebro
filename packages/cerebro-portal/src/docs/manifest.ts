// What the documentation site has: its sections, their pages and the address of each. A page is the
// Markdown file content/docs/<language>/<section>/<slug>.md, one per language; docs.test.ts keeps this
// list and the files in step. The one exception are the endpoints of the API reference, made at run time
// from the services' OpenAPI documents (api/), at /docs/api/<service>/<name>.

// A section id is a path segment under /docs, where the gateway also has the legacy alias of the docs
// API: none may be one of that API's top-level routes (health, stats, documents…).
export type SectionId = 'getting-started' | 'concepts' | 'web-portal' | 'agents' | 'cli' | 'api' | 'architecture' | 'server' | 'legal';
export type GroupId = 'memory' | 'documents' | 'flows' | 'planner' | 'hooks' | 'calendar' | 'access' | 'connecting' | 'tools' | 'system' | 'data' | 'modules' | 'project';

export type Section = {
  id: SectionId;
  /** Pages in reading order. */
  groups: { id?: GroupId; slugs: string[] }[];
};

export const SECTIONS: Section[] = [
  { id: 'getting-started', groups: [{ slugs: ['what-is-cerebro', 'install', 'first-steps'] }] },
  {
    id: 'concepts',
    groups: [
      { id: 'memory', slugs: ['memory', 'memory-kinds', 'contexts'] },
      { id: 'documents', slugs: ['documents', 'categories', 'moved-documents'] },
      { id: 'flows', slugs: ['how-a-flow-runs', 'checkpoints', 'yaml-reference'] },
      { id: 'planner', slugs: ['planner'] },
      { id: 'hooks', slugs: ['hooks'] },
      { id: 'calendar', slugs: ['calendar'] },
      { id: 'access', slugs: ['users-groups-tokens', 'roles'] },
    ],
  },
  { id: 'web-portal', groups: [{ slugs: ['sign-in', 'workspace', 'memory', 'documents', 'flows', 'planner', 'calendar', 'schedules', 'administration', 'account'] }] },
  {
    id: 'agents',
    groups: [
      { id: 'connecting', slugs: ['connect', 'skill'] },
      { id: 'tools', slugs: ['memory-tools', 'document-tools', 'flow-tools', 'planner-tools', 'access-tools'] },
    ],
  },
  { id: 'cli', groups: [{ slugs: ['install', 'memory', 'documents', 'flows', 'planner', 'access', 'maintenance'] }] },
  { id: 'api', groups: [{ slugs: ['overview'] }] },
  {
    id: 'architecture',
    groups: [
      { id: 'system', slugs: ['overview', 'repository', 'four-layers', 'request-path', 'authentication', 'authorization'] },
      { id: 'data', slugs: ['data-model', 'data-memory', 'data-documents', 'data-flows', 'data-planner', 'data-hooks', 'data-calendar', 'data-access'] },
      { id: 'modules', slugs: ['memory-retrieval', 'documents', 'flows-engine', 'mcp-server', 'clients', 'portal'] },
      { id: 'project', slugs: ['gateway', 'configuration', 'testing', 'releases', 'extending'] },
    ],
  },
  { id: 'server', groups: [{ slugs: ['deploy', 'configuration', 'calendar-sync', 'https', 'backups', 'updates', 'changelog', 'security'] }] },
];

export type Page = { id: string; section: SectionId; group?: GroupId };

/**
 * The legal pages of one instance. They are not part of the site's build: whoever runs the instance writes
 * them (legal.ts), and the site lists only those that exist. Not in SECTIONS or PAGES for that reason.
 */
export const LEGAL: Section = { id: 'legal', groups: [{ slugs: ['about', 'privacy'] }] };
export const LEGAL_PAGES: Page[] = LEGAL.groups[0]!.slugs.map((slug) => ({ id: `legal/${slug}`, section: LEGAL.id }));

/** Every page, in reading order: what "previous" and "next" walk. Its id is `<section>/<slug>`. */
export const PAGES: Page[] = SECTIONS.flatMap((section) =>
  section.groups.flatMap((group) => group.slugs.map((slug) => ({ id: `${section.id}/${slug}`, section: section.id, group: group.id }))),
);

const ENDPOINT = /^api\/(memory|docs|flows|planner|hooks|calendar|auth)\/[A-Za-z0-9_]+$/;

/** Whether an id is an endpoint's page. Whether that endpoint exists, only its service knows. */
export const isEndpoint = (id: string): boolean => ENDPOINT.test(id);

export const pageById = (id: string): Page | undefined =>
  PAGES.find((page) => page.id === id) ?? LEGAL_PAGES.find((page) => page.id === id) ?? (isEndpoint(id) ? { id, section: 'api' } : undefined);
export const sectionById = (id: string): Section | undefined => (id === LEGAL.id ? LEGAL : SECTIONS.find((section) => section.id === id));

export const HOME_URL = '/docs';
export const pageUrl = (id: string) => `${HOME_URL}/${id}`;

export type Route =
  | { kind: 'home' }
  | { kind: 'page'; page: Page }
  | { kind: 'section'; section: Section }
  | { kind: 'moved'; to: string }
  | { kind: 'missing' };

/** Pages that changed address, so that saved links keep working. */
export const MOVED: Record<string, string> = {
  'server/architecture': 'architecture/overview',
  'server/gateway': 'architecture/gateway',
  'server/testing': 'architecture/testing',
  'server/extending': 'architecture/extending',
};

/** What an address of the site shows. */
export function parsePath(pathname: string): Route {
  const [base, ...rest] = pathname.split('/').filter(Boolean);
  if (base !== 'docs') return { kind: 'missing' };
  if (!rest.length) return { kind: 'home' };
  const moved = MOVED[rest.join('/')];
  if (moved) return { kind: 'moved', to: moved };
  const page = pageById(rest.join('/'));
  if (page) return { kind: 'page', page };
  const section = rest.length === 1 ? sectionById(rest[0]!) : undefined;
  return section ? { kind: 'section', section } : { kind: 'missing' };
}
