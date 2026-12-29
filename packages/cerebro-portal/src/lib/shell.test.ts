import { describe, expect, it } from 'vitest';
import { defaultShellState, type ShellState } from 'tabdeck-ui';
import {
  EMPTY_SHELL,
  PANELS,
  PANEL_PATHS,
  allowedPanels,
  cardId,
  fromShellState,
  panelFromPath,
  parseShell,
  toShellState,
  urlFor,
  visit,
  type PortalShell,
} from './shell';

const shell = (patch: Partial<PortalShell>): PortalShell => ({ ...EMPTY_SHELL, ...patch });
const state = (patch: Partial<ShellState>): ShellState => ({ ...defaultShellState, ...patch });
const card = (id: (typeof PANELS)[number]) => ({ id, view: { type: 'card' as const, id: cardId(id) } });

describe('routes', () => {
  it('maps every panel to its URL and back', () => {
    for (const panel of PANELS) expect(panelFromPath(PANEL_PATHS[panel])).toBe(panel);
    expect(panelFromPath('/Admin/Tokens/')).toBe('tokens');
  });
  it('treats the root and unknown paths as no panel', () => {
    expect(panelFromPath('/')).toBeNull();
    expect(panelFromPath('/login')).toBeNull();
    expect(panelFromPath('/memories/x')).toBeNull();
  });
  it('limits modules to the token and administration to admins', () => {
    expect(allowedPanels((m) => m === 'docs', false)).toEqual(['documents']);
    expect(allowedPanels(() => true, true)).toEqual([...PANELS]);
    expect(allowedPanels(() => true, false)).toEqual(['memory', 'documents', 'workflows']);
  });
});

describe('visit', () => {
  it('opens the tab once and remembers the last query', () => {
    let s = visit(EMPTY_SHELL, 'memory', '?id=1', true);
    s = visit(s, 'documents', '', true);
    s = visit(s, 'memory', '?id=2', true);
    expect(s.tabs).toEqual(['memory', 'documents']);
    expect(urlFor(s, 'memory')).toBe('/memories?id=2');
    expect(urlFor(s, 'documents')).toBe('/documents');
    expect(urlFor(s, null)).toBe('/');
  });
  it('selects the category only when asked to, and ignores the Home', () => {
    expect(visit(EMPTY_SHELL, 'logs', '', true).categoryId).toBe('admin');
    expect(visit(shell({ categoryId: 'knowledge' }), 'logs', '?a=1', false).categoryId).toBe('knowledge');
    expect(visit(EMPTY_SHELL, null, '', true)).toBe(EMPTY_SHELL);
  });
});

describe('shell state', () => {
  it('shows each tab as the page card of its panel', () => {
    expect(toShellState(shell({ tabs: ['memory'] }), 'memory')).toMatchObject({ tabs: [card('memory')], activeTabId: 'memory' });
  });
  it('turns a panel picked in the sidebar into its page', () => {
    const next = state({ tabs: [card('memory'), { id: 'tab-1', view: { type: 'panel', id: 'documents' } }], activeTabId: 'tab-1' });
    const result = fromShellState(shell({ tabs: ['memory'], queries: { memory: '?id=1' } }), next);
    expect(result.active).toBe('documents');
    expect(result.shell.tabs).toEqual(['memory', 'documents']);
    expect(result.shell.queries).toEqual({ memory: '?id=1' });
  });
  it('reuses the open tab instead of duplicating it', () => {
    const next = state({ tabs: [card('memory'), card('documents'), { id: 'tab-1', view: { type: 'panel', id: 'memory' } }], activeTabId: 'tab-1' });
    const result = fromShellState(shell({ tabs: ['memory', 'documents'] }), next);
    expect(result).toMatchObject({ active: 'memory', shell: { tabs: ['memory', 'documents'] } });
  });
  it('forgets the query of a closed tab', () => {
    const result = fromShellState(shell({ tabs: ['memory'], queries: { memory: '?id=1' } }), state({}));
    expect(result).toMatchObject({ active: null, shell: { tabs: [], queries: {} } });
  });
});

describe('parseShell', () => {
  it('survives missing and corrupt values', () => {
    for (const raw of [null, '', '{', '3', 'null', '"x"']) expect(parseShell(raw)).toEqual(EMPTY_SHELL);
  });
  it('keeps only what is well formed, in the saved order', () => {
    const raw = JSON.stringify({
      tabs: ['logs', 'nope', 'memory', 'logs', 4],
      queries: { memory: '?id=1', logs: 'javascript:1', documents: '?doc=x' },
      categoryId: 'other',
      sidebarWidth: 'wide',
      categoriesHeight: 120,
    });
    expect(parseShell(raw)).toEqual({ tabs: ['logs', 'memory'], queries: { memory: '?id=1' }, categoryId: null, categoriesHeight: 120 });
  });
});
