// The portal's side of the Tabdeck shell, as pure functions: which panel or document each URL is, and
// what the shell remembers. The URL is the source of truth for the active tab (no active tab on the
// Home, at `/`); this state only keeps what a URL cannot carry.
import type { ShellState, ShellTab } from 'tabdeck-ui';
import { docUrl, parseDocParam } from './documents';

// `memory` is the Records panel: the id predates Contexts and is what browsers have stored.
export const PANELS = ['contexts', 'memory', 'categories', 'documents', 'workflows', 'users', 'tokens', 'logs', 'backup'] as const;
export type PanelId = (typeof PANELS)[number];
export const CATEGORIES = ['memory', 'documents', 'flows', 'admin'] as const;
export type CategoryId = (typeof CATEGORIES)[number];
type Module = 'memory' | 'docs' | 'flows';

// Client-side routes must not collide with the gateway's API prefixes (/memory, /docs, /flows, /auth).
export const PANEL_PATHS: Record<PanelId, string> = {
  contexts: '/contexts',
  memory: '/memories',
  categories: '/documents/categories',
  documents: '/documents',
  workflows: '/workflows',
  users: '/admin',
  tokens: '/admin/tokens',
  logs: '/admin/logs',
  backup: '/admin/backup',
};

const MODULE_OF: Partial<Record<PanelId, Module>> = { contexts: 'memory', memory: 'memory', categories: 'docs', documents: 'docs', workflows: 'flows' };
const CATEGORY_OF_MODULE: Record<Module, CategoryId> = { memory: 'memory', docs: 'documents', flows: 'flows' };

export const categoryOf = (panel: PanelId): CategoryId => {
  const module = MODULE_OF[panel];
  return module ? CATEGORY_OF_MODULE[module] : 'admin';
};

const asCategory = (value: unknown): CategoryId | null => CATEGORIES.find((category) => category === value) ?? null;

/** What a session may open: its modules, and the administration screens for admins only. */
export const allowedPanels = (canSee: (module: Module) => boolean, isAdmin: boolean): PanelId[] =>
  PANELS.filter((panel) => {
    const module = MODULE_OF[panel];
    return module ? canSee(module) : isAdmin;
  });

/** The panel a path shows, matched like the router does (any case, trailing slash). `null` is the Home. */
export function panelFromPath(pathname: string): PanelId | null {
  const path = pathname.toLowerCase().replace(/\/+$/, '');
  return PANELS.find((panel) => PANEL_PATHS[panel] === path) ?? null;
}

/** Each panel has a single card holding its page; this is that card's id. */
export const cardId = (panel: PanelId) => `${panel}-page`;

const panelOfView = (id: string): PanelId | undefined => PANELS.find((panel) => panel === id || cardId(panel) === id);

/** A tab is a panel, or one document in a tab of its own (`doc:` and its key). */
export type TabId = PanelId | `doc:${string}`;
/** An open document. The key names its tab and stays; where the document is can change. */
export type DocTab = { ref: string; title?: string };

export const docTabId = (key: string): TabId => `doc:${key}`;
export const docKeyOf = (tab: TabId): string | null => (tab.startsWith('doc:') ? tab.slice(4) : null);

/** The `category/slug` the address shows in a tab of its own, if it does. */
export function docFromUrl(panel: PanelId | null, search: string): string | null {
  if (panel !== 'documents') return null;
  const ref = parseDocParam(new URLSearchParams(search).get('doc'));
  return ref && `${ref.category}/${ref.slug}`;
}

export type PortalShell = {
  /** Open tabs in order: one per panel and one per open document. */
  tabs: TabId[];
  /** The documents of the `doc:` tabs, by key. */
  docs: Record<string, DocTab>;
  /** Last query string of each open panel tab (`?id=...`), restored when the tab is activated again. */
  queries: Partial<Record<PanelId, string>>;
  categoryId: CategoryId | null;
  sidebarWidth?: number;
  categoriesHeight?: number;
};

export const EMPTY_SHELL: PortalShell = { tabs: [], docs: {}, queries: {}, categoryId: null };

export const shellStorageKey = (user: string) => `cerebro.shell.${user}`;

const findDoc = (shell: PortalShell, ref: string): string | undefined => Object.keys(shell.docs).find((key) => shell.docs[key]!.ref === ref);

/** Reads what was saved, keeping only what is well formed: a corrupt value never breaks the portal. */
export function parseShell(raw: string | null): PortalShell {
  let saved: Record<string, unknown>;
  try {
    const value: unknown = JSON.parse(raw ?? 'null');
    if (!value || typeof value !== 'object') return EMPTY_SHELL;
    saved = value as Record<string, unknown>;
  } catch {
    return EMPTY_SHELL;
  }
  const savedDocs = (saved.docs && typeof saved.docs === 'object' ? saved.docs : {}) as Record<string, unknown>;
  const docs: PortalShell['docs'] = {};
  const tabs: TabId[] = [];
  for (const entry of Array.isArray(saved.tabs) ? saved.tabs : []) {
    if (tabs.includes(entry as TabId)) continue;
    const panel = PANELS.find((p) => p === entry);
    if (panel) tabs.push(panel);
    else if (typeof entry === 'string' && entry.startsWith('doc:')) {
      const key = entry.slice(4);
      const doc = savedDocs[key] as Partial<DocTab> | undefined;
      if (!key || typeof doc?.ref !== 'string' || !parseDocParam(doc.ref)) continue;
      docs[key] = { ref: doc.ref, ...(typeof doc.title === 'string' ? { title: doc.title } : {}) };
      tabs.push(docTabId(key));
    }
  }
  const queries: PortalShell['queries'] = {};
  if (saved.queries && typeof saved.queries === 'object') {
    for (const panel of PANELS.filter((p) => tabs.includes(p))) {
      let query = (saved.queries as Record<string, unknown>)[panel];
      if (typeof query !== 'string' || !query.startsWith('?')) continue;
      // Earlier versions showed a document over the list, as `?doc=`: it is a tab of its own now.
      if (panel === 'documents') {
        const params = new URLSearchParams(query);
        params.delete('doc');
        query = params.size ? `?${params}` : '';
      }
      if (query) queries[panel] = query as string;
    }
  }
  const size = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) ? value : undefined);
  return {
    tabs,
    docs,
    queries,
    categoryId: asCategory(saved.categoryId),
    sidebarWidth: size(saved.sidebarWidth),
    // 180 was the fixed default of earlier versions, saved as if it had been chosen: fit instead.
    categoriesHeight: saved.categoriesHeight === 180 ? undefined : size(saved.categoriesHeight),
  };
}

/** The tab the address is showing; `null` is the Home. */
export function activeTab(shell: PortalShell, panel: PanelId | null, search: string): TabId | null {
  const ref = docFromUrl(panel, search);
  if (!ref) return panel;
  const key = findDoc(shell, ref);
  return key === undefined ? null : docTabId(key);
}

/**
 * Brings the state up to date with the URL: opens the tab of the panel, or of the document, if it
 * is not open, and remembers the panel's query. `follow` also selects its category, for when the
 * screen changed. `title` names a document tab being opened, until the document arrives.
 */
export function visit(shell: PortalShell, panel: PanelId | null, search: string, follow: boolean, title?: string): PortalShell {
  if (!panel) return shell;
  const categoryId = follow ? categoryOf(panel) : shell.categoryId;
  const ref = docFromUrl(panel, search);
  if (ref) {
    if (findDoc(shell, ref) !== undefined) return { ...shell, categoryId };
    const key = `d${1 + Math.max(0, ...Object.keys(shell.docs).map((k) => Number(k.slice(1)) || 0))}`;
    return {
      ...shell,
      tabs: [...shell.tabs, docTabId(key)],
      docs: { ...shell.docs, [key]: { ref, ...(title ? { title } : {}) } },
      categoryId,
    };
  }
  return {
    ...shell,
    tabs: shell.tabs.includes(panel) ? shell.tabs : [...shell.tabs, panel],
    queries: { ...shell.queries, [panel]: search },
    categoryId,
  };
}

/** Where activating a tab goes: the panel or document as it was left, or the Home. */
export function urlFor(shell: PortalShell, tab: TabId | null): string {
  if (!tab) return '/';
  const key = docKeyOf(tab);
  if (key === null) return PANEL_PATHS[tab as PanelId] + (shell.queries[tab as PanelId] ?? '');
  const ref = parseDocParam(shell.docs[key]?.ref ?? null);
  return ref ? docUrl(ref.category, ref.slug) : PANEL_PATHS.documents;
}

export function toShellState(shell: PortalShell, active: TabId | null): Partial<ShellState> {
  return {
    tabs: shell.tabs.map((tab): ShellTab => {
      const key = docKeyOf(tab);
      return key === null
        ? { id: tab, view: { type: 'card', id: cardId(tab as PanelId) } }
        : { id: tab, view: { type: 'item', id: key, panel: 'documents', title: shell.docs[key]?.title } };
    }),
    activeTabId: active,
    categoryId: shell.categoryId,
    ...(shell.sidebarWidth === undefined ? {} : { sidebarWidth: shell.sidebarWidth }),
    ...(shell.categoriesHeight === undefined ? {} : { categoriesHeight: shell.categoriesHeight }),
  };
}

/**
 * Takes a change made by the shell. Picking a panel in the sidebar or the search opens a panel view
 * (a list of cards): it becomes the panel's page right away, in the tab that already has it if any.
 */
export function fromShellState(shell: PortalShell, next: ShellState): { shell: PortalShell; active: TabId | null } {
  const tabs: TabId[] = [];
  const docs: PortalShell['docs'] = {};
  let active: TabId | null = null;
  for (const tab of next.tabs) {
    let id: TabId;
    if (tab.view.type === 'item') {
      const doc = shell.docs[tab.view.id];
      if (!doc) continue;
      docs[tab.view.id] = doc;
      id = docTabId(tab.view.id);
    } else {
      const panel = panelOfView(tab.view.id);
      if (!panel) continue;
      id = panel;
    }
    if (tab.id === next.activeTabId) active = id;
    if (!tabs.includes(id)) tabs.push(id);
  }
  const queries: PortalShell['queries'] = {};
  // A closed tab forgets its query.
  for (const panel of PANELS) if (tabs.includes(panel) && shell.queries[panel] !== undefined) queries[panel] = shell.queries[panel];
  return {
    shell: {
      tabs,
      docs,
      queries,
      categoryId: asCategory(next.categoryId),
      sidebarWidth: next.sidebarWidth,
      categoriesHeight: next.categoriesHeight,
    },
    active,
  };
}

/** Closes a document's tab. `left` is the tab to show if it was the active one. */
export function closeDoc(shell: PortalShell, key: string): { shell: PortalShell; left: TabId | null } {
  const at = shell.tabs.indexOf(docTabId(key));
  if (at < 0) return { shell, left: null };
  const docs = { ...shell.docs };
  delete docs[key];
  return { shell: { ...shell, tabs: shell.tabs.filter((_, i) => i !== at), docs }, left: shell.tabs[at - 1] ?? null };
}

/**
 * A document was loaded, renamed or moved. If another tab already shows where it is now, this one
 * closes and `duplicate` is the one to show instead.
 */
export function updateDoc(shell: PortalShell, key: string, changes: Partial<DocTab>): { shell: PortalShell; duplicate: TabId | null } {
  const doc = shell.docs[key];
  if (!doc) return { shell, duplicate: null };
  const next = { ...doc, ...changes };
  if (next.ref === doc.ref && next.title === doc.title) return { shell, duplicate: null };
  const other = next.ref === doc.ref ? undefined : findDoc(shell, next.ref);
  if (other !== undefined) return { shell: closeDoc(shell, key).shell, duplicate: docTabId(other) };
  return { shell: { ...shell, docs: { ...shell.docs, [key]: next } }, duplicate: null };
}
