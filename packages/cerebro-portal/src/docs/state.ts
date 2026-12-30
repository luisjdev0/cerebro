// The site's side of the Tabdeck shell, as pure functions. As in the portal, the address says which tab
// is active (none on the Home, at /docs); this state keeps what an address cannot carry. A tab is a page
// and its id is the page's.
import type { ShellState, ShellTab } from 'tabdeck-ui';
import { isEndpoint, pageById, sectionById, type SectionId } from './manifest';

export const STATE_KEY = 'cerebro.docs.shell';

const SIZES = ['sidebarWidth', 'categoriesHeight', 'asideWidth'] as const;

export type DocsState = {
  tabs: string[];
  categoryId: SectionId | null;
  sidebarWidth?: number;
  categoriesHeight?: number;
  asideWidth?: number;
  asideHidden?: boolean;
  /** The services of the API reference whose endpoints the sidebar lists. */
  openServices?: string[];
};

export const EMPTY_STATE: DocsState = { tabs: [], categoryId: null };

/** A section the sidebar can show the pages of. */
const listed = (value: unknown): SectionId | null => {
  const section = typeof value === 'string' ? sectionById(value) : undefined;
  return section?.groups.length ? section.id : null;
};

/** Reads what was saved, keeping only what is well formed and still exists. */
export function parseState(raw: string | null): DocsState {
  let saved: Record<string, unknown>;
  try {
    const value: unknown = JSON.parse(raw ?? 'null');
    if (!value || typeof value !== 'object') return EMPTY_STATE;
    saved = value as Record<string, unknown>;
  } catch {
    return EMPTY_STATE;
  }
  const tabs = (Array.isArray(saved.tabs) ? saved.tabs : []).filter(
    (tab, i, all): tab is string => typeof tab === 'string' && !!pageById(tab) && all.indexOf(tab) === i,
  );
  const state: DocsState = { tabs, categoryId: listed(saved.categoryId) };
  for (const size of SIZES) if (Number.isFinite(saved[size])) state[size] = saved[size] as number;
  if (typeof saved.asideHidden === 'boolean') state.asideHidden = saved.asideHidden;
  if (Array.isArray(saved.openServices)) state.openServices = saved.openServices.filter((id): id is string => typeof id === 'string');
  return state;
}

/**
 * What a history entry remembers about its tab after "previous" or "next": the page to take the place
 * of, and the position to open at when there is none.
 */
export type TabHint = { swap?: string; at?: number };

/**
 * Opens the tab of the page an address shows, if it is not open, and selects its section. With a hint
 * the new tab takes the place of another one, or goes back to where it was.
 */
export function visit(state: DocsState, page: string | null, hint?: TabHint | null): DocsState {
  const found = page ? pageById(page) : undefined;
  if (!found) return state;
  let { tabs } = state;
  if (!tabs.includes(found.id)) {
    const swap = hint?.swap ? tabs.indexOf(hint.swap) : -1;
    const at = Number.isInteger(hint?.at) && hint!.at! >= 0 ? hint!.at! : tabs.length;
    tabs = swap >= 0 ? tabs.map((tab, i) => (i === swap ? found.id : tab)) : [...tabs.slice(0, at), found.id, ...tabs.slice(at)];
  }
  const service = isEndpoint(found.id) ? found.id.split('/')[1]! : null;
  const open = state.openServices ?? [];
  return { ...state, tabs, categoryId: found.section, ...(service && !open.includes(service) ? { openServices: [...open, service] } : {}) };
}

/** Lists or hides the endpoints of a service. */
export const toggleService = (state: DocsState, service: string): DocsState => {
  const open = state.openServices ?? [];
  return { ...state, openServices: open.includes(service) ? open.filter((id) => id !== service) : [...open, service] };
};

/** Closes a page's tab. */
export const closeTab = (state: DocsState, page: string): DocsState => ({ ...state, tabs: state.tabs.filter((tab) => tab !== page) });

/** Each page is a panel with a single card holding it; this is that card's id. */
export const cardId = (page: string) => `${page}#page`;

export function toShellState(state: DocsState, active: string | null): Partial<ShellState> {
  const sizes = Object.fromEntries(SIZES.flatMap((size) => (state[size] === undefined ? [] : [[size, state[size]]])));
  return {
    tabs: state.tabs.map((id): ShellTab => ({ id, view: { type: 'card', id: cardId(id) } })),
    activeTabId: active,
    categoryId: state.categoryId,
    ...sizes,
    ...(state.asideHidden === undefined ? {} : { asideHidden: state.asideHidden }),
  };
}

/** Takes a change made by the shell: the sidebar and the search add tabs with ids of their own. */
export function fromShellState(state: DocsState, next: ShellState): { state: DocsState; active: string | null } {
  const tabs: string[] = [];
  let active: string | null = null;
  for (const tab of next.tabs) {
    const id = tab.view.id.replace(/#page$/, '');
    if (!pageById(id)) continue;
    if (tab.id === next.activeTabId) active = id;
    if (!tabs.includes(id)) tabs.push(id);
  }
  return {
    state: {
      tabs,
      // A section that lists nothing is never selected.
      categoryId: listed(next.categoryId) ?? state.categoryId,
      sidebarWidth: next.sidebarWidth,
      categoriesHeight: next.categoriesHeight,
      asideWidth: next.asideWidth,
      asideHidden: next.asideHidden,
      ...(state.openServices ? { openServices: state.openServices } : {}),
    },
    active,
  };
}
