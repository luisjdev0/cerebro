// The portal's side of the Tabdeck shell, as pure functions: which panel, document or flow each URL is, and
// what the shell remembers. The URL is the source of truth for the active tab (no active tab on the
// Home, at `/`); this state only keeps what a URL cannot carry.
import { defaultShellState, type ShellState, type ShellTab } from 'tabdeck-ui';
import { connectUrl, eventUrl } from './calendar';
import { docUrl, parseDocParam } from './documents';
import { flowUrl } from './flows';
import { projectUrl } from './planner';
import { scheduleUrl } from './schedules';

// `memory` is the Records panel: the id predates Contexts and is what browsers have stored.
// `workflows` is the Flows list: the id predates the three flows panels and is what browsers have stored.
export const PANELS = ['contexts', 'memory', 'categories', 'documents', 'flowCategories', 'workflows', 'runs', 'projects', 'myTasks', 'timeline', 'calendar', 'connections', 'devices', 'schedules', 'scripts', 'users', 'groups', 'tokens', 'logs', 'integrations', 'backup', 'account', 'newDocument'] as const;
export type PanelId = (typeof PANELS)[number];
export const CATEGORIES = ['memory', 'documents', 'flows', 'planner', 'calendar', 'schedules', 'admin'] as const;
export type CategoryId = (typeof CATEGORIES)[number];
type Module = 'memory' | 'docs' | 'flows' | 'planner' | 'calendar';

// Client-side routes must not collide with the gateway's prefixes (/memory, /docs, /flows, /auth, /api, /mcp).
export const PANEL_PATHS: Record<PanelId, string> = {
  contexts: '/contexts',
  memory: '/memories',
  categories: '/documents/categories',
  documents: '/documents',
  flowCategories: '/workflows/categories',
  workflows: '/workflows',
  runs: '/workflows/runs',
  projects: '/projects',
  myTasks: '/my-tasks',
  timeline: '/timeline',
  calendar: '/calendar',
  connections: '/calendar/connections',
  devices: '/calendar/devices',
  schedules: '/schedules',
  scripts: '/scripts',
  users: '/admin',
  groups: '/admin/groups',
  tokens: '/admin/tokens',
  logs: '/admin/logs',
  integrations: '/admin/integrations',
  backup: '/admin/backup',
  account: '/account',
  newDocument: '/documents/new',
};

const MODULE_OF: Partial<Record<PanelId, Module>> = { contexts: 'memory', memory: 'memory', categories: 'docs', documents: 'docs', newDocument: 'docs', flowCategories: 'flows', workflows: 'flows', runs: 'flows', projects: 'planner', myTasks: 'planner', timeline: 'planner', calendar: 'calendar', connections: 'calendar', devices: 'calendar' };
const CATEGORY_OF_MODULE: Record<Module, CategoryId> = { memory: 'memory', docs: 'documents', flows: 'flows', planner: 'planner', calendar: 'calendar' };

/** Screens with a tab but no entry in the sidebar or the search: opened from somewhere else. */
export const UNLISTED = ['account', 'newDocument'] as const;
export type UnlistedPanel = (typeof UNLISTED)[number];
const asUnlisted = (id: string): UnlistedPanel | undefined => UNLISTED.find((panel) => panel === id);

/** Screens of no module that have a category of their own; only administrators see them, like the rest without one. */
const SCHEDULE_PANELS: readonly PanelId[] = ['schedules', 'scripts'];

/** `null` for the account page, which is in no category: the avatar menu leads there. */
export const categoryOf = (panel: PanelId): CategoryId | null => {
  if (panel === 'account') return null;
  if (SCHEDULE_PANELS.includes(panel)) return 'schedules';
  const module = MODULE_OF[panel];
  return module ? CATEGORY_OF_MODULE[module] : 'admin';
};

const asCategory = (value: unknown): CategoryId | null => CATEGORIES.find((category) => category === value) ?? null;

/** What a session may open: its account, its modules, and the administration screens for admins only. */
export const allowedPanels = (canSee: (module: Module) => boolean, isAdmin: boolean): PanelId[] =>
  PANELS.filter((panel) => {
    if (panel === 'account') return true;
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

/** A tab is a panel, or one document, flow, project or schedule in a tab of its own (`doc:` and its key). */
export type TabId = PanelId | `doc:${string}`;
export type ItemKind = 'doc' | 'flow' | 'project' | 'schedule' | 'event' | 'connection';
const NAMED_KINDS: readonly string[] = ['flow', 'project', 'schedule', 'event', 'connection'];
/**
 * An open document, flow, project, schedule or calendar form. The key names its tab and stays; where it is
 * can change. `ref` is `category/slug` for a document, the code for a flow, the slug for a project, the id
 * (or `new`) for a schedule or an event; for a connection, `new` or the account whose calendars are chosen.
 * `kind` is left out for documents.
 */
export type DocTab = { ref: string; title?: string; kind?: Exclude<ItemKind, 'doc'> };

export const docTabId = (key: string): TabId => `doc:${key}`;
export const docKeyOf = (tab: TabId): string | null => (tab.startsWith('doc:') ? tab.slice(4) : null);
export const kindOf = (item: Pick<DocTab, 'kind'>): ItemKind => item.kind ?? 'doc';
/** The list each kind of item belongs to. */
const ITEM_PANEL: Record<ItemKind, PanelId> = { doc: 'documents', flow: 'workflows', project: 'projects', schedule: 'schedules', event: 'calendar', connection: 'connections' };

/** The `category/slug` the address shows in a tab of its own, if it does. */
export function docFromUrl(panel: PanelId | null, search: string): string | null {
  if (panel !== 'documents') return null;
  const ref = parseDocParam(new URLSearchParams(search).get('doc'));
  return ref && `${ref.category}/${ref.slug}`;
}

/** The document, flow or project the address shows in a tab of its own, if it does. */
export function itemFromUrl(panel: PanelId | null, search: string): { kind: ItemKind; ref: string } | null {
  const doc = docFromUrl(panel, search);
  if (doc) return { kind: 'doc', ref: doc };
  const code = panel === 'workflows' ? new URLSearchParams(search).get('flow') : null;
  if (code) return { kind: 'flow', ref: code };
  const project = panel === 'projects' ? new URLSearchParams(search).get('project') : null;
  if (project) return { kind: 'project', ref: project };
  const schedule = panel === 'schedules' ? new URLSearchParams(search).get('edit') : null;
  if (schedule) return { kind: 'schedule', ref: schedule };
  const event = panel === 'calendar' ? new URLSearchParams(search).get('edit') : null;
  if (event) return { kind: 'event', ref: event };
  const connection = panel === 'connections' ? new URLSearchParams(search).get('connect') : null;
  return connection ? { kind: 'connection', ref: connection } : null;
}

/** Where an address of an earlier screen leads now; `null` if it is still good as it is. */
export function redirectFor(pathname: string, search: string): string | null {
  const panel = panelFromPath(pathname);
  const params = new URLSearchParams(search);
  let to: PanelId;
  // Runs were a tab of the Flows screen, and groups one of the users screen.
  if (panel === 'workflows' && params.get('tab') === 'runs') to = 'runs';
  else if (panel === 'users' && (params.get('tab') === 'groups' || params.has('group'))) {
    to = 'groups';
    params.delete('user');
  } else return null;
  params.delete('tab');
  return PANEL_PATHS[to] + (params.size ? `?${params}` : '');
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
  /** The cards pinned to the Home, and how often each was opened: the Home of a phone shows them. */
  home?: ShellState['home'];
  usage?: ShellState['usage'];
};

export const EMPTY_SHELL: PortalShell = { tabs: [], docs: {}, queries: {}, categoryId: null };

export const shellStorageKey = (user: string) => `cerebro.shell.${user}`;

const findItem = (shell: PortalShell, kind: ItemKind, ref: string): string | undefined =>
  Object.keys(shell.docs).find((key) => shell.docs[key]!.ref === ref && kindOf(shell.docs[key]!) === kind);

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
  const savedQueries = { ...((saved.queries && typeof saved.queries === 'object' ? saved.queries : {}) as Record<string, unknown>) };
  // A screen left on what is now a screen of its own moves there, with what it was showing.
  const moved = new Map<unknown, PanelId>();
  for (const panel of PANELS) {
    const query = savedQueries[panel];
    const to = typeof query === 'string' ? redirectFor(PANEL_PATHS[panel], query) : null;
    if (!to) continue;
    const [path = '', rest] = to.split('?');
    const target = panelFromPath(path)!;
    moved.set(panel, target);
    delete savedQueries[panel];
    if (rest) savedQueries[target] = `?${rest}`;
  }
  for (const saveEntry of Array.isArray(saved.tabs) ? saved.tabs : []) {
    const entry = moved.get(saveEntry) ?? saveEntry;
    if (tabs.includes(entry as TabId)) continue;
    const panel = PANELS.find((p) => p === entry);
    if (panel) tabs.push(panel);
    else if (typeof entry === 'string' && entry.startsWith('doc:')) {
      const key = entry.slice(4);
      const doc = savedDocs[key] as Partial<DocTab> | undefined;
      if (!key || typeof doc?.ref !== 'string') continue;
      const named = NAMED_KINDS.includes(doc.kind ?? '');
      if (named ? !doc.ref : !parseDocParam(doc.ref)) continue;
      docs[key] = { ref: doc.ref, ...(typeof doc.title === 'string' ? { title: doc.title } : {}), ...(named ? { kind: doc.kind } : {}) };
      tabs.push(docTabId(key));
    }
  }
  const queries: PortalShell['queries'] = {};
  for (const panel of PANELS.filter((p) => tabs.includes(p))) {
    let query = savedQueries[panel];
    if (typeof query !== 'string' || !query.startsWith('?')) continue;
    // Earlier versions showed a document or a flow over the list: each is a tab of its own now.
    if (panel === 'documents' || panel === 'workflows') {
      const params = new URLSearchParams(query);
      params.delete(panel === 'documents' ? 'doc' : 'flow');
      params.delete('tab');
      query = params.size ? `?${params}` : '';
    }
    if (query) queries[panel] = query as string;
  }
  const size = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) ? value : undefined);
  const home = saved.home as PortalShell['home'];
  const usage = Object.entries((saved.usage && typeof saved.usage === 'object' ? saved.usage : {}) as Record<string, unknown>).filter(
    (entry): entry is [string, number] => size(entry[1]) !== undefined,
  );
  return {
    ...(home && typeof home === 'object' && Array.isArray(home.blocks) ? { home } : {}),
    ...(usage.length ? { usage: Object.fromEntries(usage) } : {}),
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
  const item = itemFromUrl(panel, search);
  if (!item) return panel;
  const key = findItem(shell, item.kind, item.ref);
  return key === undefined ? null : docTabId(key);
}

/**
 * Brings the state up to date with the URL: opens the tab of the panel, or of the document or flow, if it
 * is not open, and remembers the panel's query. `follow` also selects its category, for when the
 * screen changed. `title` names a document tab being opened, until the document arrives.
 */
export function visit(shell: PortalShell, panel: PanelId | null, search: string, follow: boolean, title?: string): PortalShell {
  if (!panel) return shell;
  const categoryId = (follow ? categoryOf(panel) : null) ?? shell.categoryId;
  const item = itemFromUrl(panel, search);
  if (item) {
    const { kind, ref } = item;
    if (findItem(shell, kind, ref) !== undefined) return { ...shell, categoryId };
    const key = `${kind[0]}${1 + Math.max(0, ...Object.keys(shell.docs).map((k) => Number(k.slice(1)) || 0))}`;
    return {
      ...shell,
      tabs: [...shell.tabs, docTabId(key)],
      docs: { ...shell.docs, [key]: { ref, ...(title ? { title } : {}), ...(kind === 'doc' ? {} : { kind }) } },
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
  const item = shell.docs[key];
  if (item?.kind === 'flow') return flowUrl(item.ref);
  if (item?.kind === 'project') return projectUrl(item.ref);
  if (item?.kind === 'schedule') return scheduleUrl(item.ref);
  if (item?.kind === 'event') return eventUrl(item.ref);
  if (item?.kind === 'connection') return connectUrl(item.ref);
  const ref = parseDocParam(item?.ref ?? null);
  return ref ? docUrl(ref.category, ref.slug) : PANEL_PATHS.documents;
}

/**
 * Unlisted screens are drawn by the shell as items, so that they have no sidebar entry nor search
 * result. An item still needs a panel of the navigation: `host` for the account.
 */
export type AccountTab = { host: string; title: string; newDocument?: string };

export function toShellState(shell: PortalShell, active: TabId | null, account: AccountTab = { host: 'contexts', title: '' }): Partial<ShellState> {
  return {
    tabs: shell.tabs.map((tab): ShellTab => {
      if (tab === 'account') return { id: tab, view: { type: 'item', id: tab, panel: account.host, title: account.title } };
      if (tab === 'newDocument') return { id: tab, view: { type: 'item', id: tab, panel: 'documents', title: account.newDocument } };
      const key = docKeyOf(tab);
      return key === null
        ? { id: tab, view: { type: 'card', id: cardId(tab as PanelId) } }
        : { id: tab, view: { type: 'item', id: key, panel: ITEM_PANEL[kindOf(shell.docs[key] ?? {})], title: shell.docs[key]?.title } };
    }),
    activeTabId: active,
    categoryId: shell.categoryId,
    ...(shell.sidebarWidth === undefined ? {} : { sidebarWidth: shell.sidebarWidth }),
    ...(shell.categoriesHeight === undefined ? {} : { categoriesHeight: shell.categoriesHeight }),
    ...(shell.home === undefined ? {} : { home: shell.home }),
    ...(shell.usage === undefined ? {} : { usage: shell.usage }),
  };
}

/**
 * Takes a change made by the shell. Picking a panel in the sidebar or the search opens a panel view
 * (a list of cards): it becomes the panel's page right away, in the tab that already has it if any.
 */
export function fromShellState(shell: PortalShell, next: ShellState, wasActive: TabId | null = null): { shell: PortalShell; active: TabId | null } {
  const tabs: TabId[] = [];
  const docs: PortalShell['docs'] = {};
  let active: TabId | null = null;
  for (const tab of next.tabs) {
    let id: TabId;
    const unlisted = tab.view.type === 'item' ? asUnlisted(tab.view.id) : undefined;
    if (unlisted) {
      id = unlisted;
    } else if (tab.view.type === 'item') {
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
      // Showing the account must not move the sidebar to the category of its host panel.
      categoryId: active === 'account' && wasActive !== 'account' ? shell.categoryId : asCategory(next.categoryId),
      sidebarWidth: next.sidebarWidth,
      categoriesHeight: next.categoriesHeight,
      ...(next.home && next.home !== defaultShellState.home ? { home: next.home } : {}),
      ...(next.usage && Object.keys(next.usage).length ? { usage: next.usage } : {}),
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
  const other = next.ref === doc.ref ? undefined : findItem(shell, kindOf(next), next.ref);
  if (other !== undefined) return { shell: closeDoc(shell, key).shell, duplicate: docTabId(other) };
  return { shell: { ...shell, docs: { ...shell.docs, [key]: next } }, duplicate: null };
}
