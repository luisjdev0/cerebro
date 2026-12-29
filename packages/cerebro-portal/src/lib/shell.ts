// The portal's side of the Tabdeck shell, as pure functions: which panel each URL is, and what the
// shell remembers. The URL is the source of truth for the active tab (no active tab on the Home, at
// `/`); this state only keeps what a URL cannot carry.
import type { ShellState } from 'tabdeck-ui';

// `memory` is the Records panel: the id predates Contexts and is what browsers have stored.
export const PANELS = ['contexts', 'memory', 'documents', 'workflows', 'users', 'tokens', 'logs', 'backup'] as const;
export type PanelId = (typeof PANELS)[number];
export const CATEGORIES = ['memory', 'knowledge', 'admin'] as const;
export type CategoryId = (typeof CATEGORIES)[number];
type Module = 'memory' | 'docs' | 'flows';

// Client-side routes must not collide with the gateway's API prefixes (/memory, /docs, /flows, /auth).
export const PANEL_PATHS: Record<PanelId, string> = {
  contexts: '/contexts',
  memory: '/memories',
  documents: '/documents',
  workflows: '/workflows',
  users: '/admin',
  tokens: '/admin/tokens',
  logs: '/admin/logs',
  backup: '/admin/backup',
};

const MODULE_OF: Partial<Record<PanelId, Module>> = { contexts: 'memory', memory: 'memory', documents: 'docs', workflows: 'flows' };

export const categoryOf = (panel: PanelId): CategoryId =>
  MODULE_OF[panel] === 'memory' ? 'memory' : MODULE_OF[panel] ? 'knowledge' : 'admin';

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

export type PortalShell = {
  /** Open tabs in order, one per panel. */
  tabs: PanelId[];
  /** Last query string of each open tab (`?id=...`), restored when the tab is activated again. */
  queries: Partial<Record<PanelId, string>>;
  categoryId: CategoryId | null;
  sidebarWidth?: number;
  categoriesHeight?: number;
};

export const EMPTY_SHELL: PortalShell = { tabs: [], queries: {}, categoryId: null };

export const shellStorageKey = (user: string) => `cerebro.shell.${user}`;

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
  const tabs = Array.isArray(saved.tabs) ? [...new Set(PANELS.filter((p) => (saved.tabs as unknown[]).includes(p)))] : [];
  // Keeps the saved order, not the order of PANELS.
  tabs.sort((a, b) => (saved.tabs as unknown[]).indexOf(a) - (saved.tabs as unknown[]).indexOf(b));
  const queries: PortalShell['queries'] = {};
  if (saved.queries && typeof saved.queries === 'object') {
    for (const panel of tabs) {
      const query = (saved.queries as Record<string, unknown>)[panel];
      if (typeof query === 'string' && query.startsWith('?')) queries[panel] = query;
    }
  }
  const size = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) ? value : undefined);
  return {
    tabs,
    queries,
    categoryId: asCategory(saved.categoryId),
    sidebarWidth: size(saved.sidebarWidth),
    categoriesHeight: size(saved.categoriesHeight),
  };
}

/**
 * Brings the state up to date with the URL: opens the tab of the panel if it is not open and
 * remembers its query. `follow` also selects its category, for when the screen changed.
 */
export function visit(shell: PortalShell, panel: PanelId | null, search: string, follow: boolean): PortalShell {
  if (!panel) return shell;
  return {
    ...shell,
    tabs: shell.tabs.includes(panel) ? shell.tabs : [...shell.tabs, panel],
    queries: { ...shell.queries, [panel]: search },
    categoryId: follow ? categoryOf(panel) : shell.categoryId,
  };
}

/** Where activating a tab goes: the panel as it was left, or the Home. */
export const urlFor = (shell: PortalShell, panel: PanelId | null): string =>
  panel ? PANEL_PATHS[panel] + (shell.queries[panel] ?? '') : '/';

export function toShellState(shell: PortalShell, active: PanelId | null): Partial<ShellState> {
  return {
    tabs: shell.tabs.map((panel) => ({ id: panel, view: { type: 'card', id: cardId(panel) } })),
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
export function fromShellState(shell: PortalShell, next: ShellState): { shell: PortalShell; active: PanelId | null } {
  const tabs: PanelId[] = [];
  let active: PanelId | null = null;
  for (const tab of next.tabs) {
    const panel = panelOfView(tab.view.id);
    if (!panel) continue;
    if (tab.id === next.activeTabId) active = panel;
    if (!tabs.includes(panel)) tabs.push(panel);
  }
  const queries: PortalShell['queries'] = {};
  // A closed tab forgets its query.
  for (const panel of tabs) if (shell.queries[panel] !== undefined) queries[panel] = shell.queries[panel];
  return {
    shell: {
      tabs,
      queries,
      categoryId: asCategory(next.categoryId),
      sidebarWidth: next.sidebarWidth,
      categoriesHeight: next.categoriesHeight,
    },
    active,
  };
}
