// The site's side of the Tabdeck shell, as pure functions. As in the portal, the address says which tab
// is active (none on the Home, at /docs); this state keeps what an address cannot carry. A tab is a page
// and its id is the page's.
import type { ShellState, ShellTab } from 'tabdeck-ui';
import { pageById, sectionById, type SectionId } from './manifest';

export const STATE_KEY = 'cerebro.docs.shell';

const SIZES = ['sidebarWidth', 'categoriesHeight', 'asideWidth'] as const;

export type DocsState = {
  tabs: string[];
  categoryId: SectionId | null;
  sidebarWidth?: number;
  categoriesHeight?: number;
  asideWidth?: number;
  asideHidden?: boolean;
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
  return state;
}

/** Opens the tab of the page an address shows, if it is not open, and selects its section. */
export function visit(state: DocsState, page: string | null): DocsState {
  const found = page ? pageById(page) : undefined;
  if (!found) return state;
  return { ...state, tabs: state.tabs.includes(found.id) ? state.tabs : [...state.tabs, found.id], categoryId: found.section };
}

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
      // Sections that list nothing (not written yet, or a link) are never selected.
      categoryId: listed(next.categoryId) ?? state.categoryId,
      sidebarWidth: next.sidebarWidth,
      categoriesHeight: next.categoriesHeight,
      asideWidth: next.asideWidth,
      asideHidden: next.asideHidden,
    },
    active,
  };
}
