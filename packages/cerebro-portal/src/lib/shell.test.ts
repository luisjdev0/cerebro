import { describe, expect, it } from 'vitest';
import { defaultShellState, type ShellState } from 'tabdeck-ui';
import { EMPTY_SHELL, PANELS, PANEL_PATHS, activeTab, allowedPanels, closeDoc, docFromUrl, updateDoc, cardId, categoryOf, fromShellState, panelFromPath, redirectFor, parseShell, toShellState, urlFor, visit, type PortalShell } from './shell';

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
    expect(allowedPanels((m) => m === 'docs', false)).toEqual(['categories', 'documents', 'account', 'newDocument']);
    expect(allowedPanels(() => true, true)).toEqual([...PANELS]);
    expect(allowedPanels(() => true, false)).toEqual(['contexts', 'memory', 'categories', 'documents', 'flowCategories', 'workflows', 'runs', 'projects', 'myTasks', 'timeline', 'calendar', 'connections', 'devices', 'account', 'newDocument']);
    expect(allowedPanels((m) => m === 'calendar', false)).toEqual(['calendar', 'connections', 'devices', 'account']);
    expect(allowedPanels((m) => m === 'planner', false)).toEqual(['projects', 'myTasks', 'timeline', 'account']);
    expect(allowedPanels((m) => m === 'memory', false)).toEqual(['contexts', 'memory', 'account']);
  });
});

describe('categories', () => {
  it('groups panels by module, with administration apart', () => {
    expect(PANELS.map(categoryOf)).toEqual(['memory', 'memory', 'documents', 'documents', 'flows', 'flows', 'flows', 'planner', 'planner', 'planner', 'calendar', 'calendar', 'calendar', 'schedules', 'schedules', 'admin', 'admin', 'admin', 'admin', 'admin', 'admin', null, 'documents']);
  });
  it('accepts what earlier versions stored: the Knowledge category, which is gone', () => {
    const old = parseShell(JSON.stringify({ tabs: ['memory'], queries: { memory: '?id=1' }, categoryId: 'knowledge' }));
    expect(old).toMatchObject({ tabs: ['memory'], queries: { memory: '?id=1' }, categoryId: null });
    expect(visit(old, 'memory', '?id=1', true).categoryId).toBe('memory');
    expect(parseShell(JSON.stringify({ categoryId: 'memory' })).categoryId).toBe('memory');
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
    expect(visit(shell({ categoryId: 'flows' }), 'logs', '?a=1', false).categoryId).toBe('flows');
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
    expect(parseShell(raw)).toEqual({ tabs: ['logs', 'memory'], docs: {}, queries: { memory: '?id=1' }, categoryId: null, categoriesHeight: 120 });
  });
});

describe('document tabs', () => {
  const two = () => visit(visit(EMPTY_SHELL, 'documents', '?doc=n/a', true, 'A'), 'documents', '?doc=n%2Fb', true);

  it('opens one tab per document, apart from the list', () => {
    let s = two();
    expect(s.tabs).toEqual(['doc:d1', 'doc:d2']);
    expect(s.docs).toEqual({ d1: { ref: 'n/a', title: 'A' }, d2: { ref: 'n/b' } });
    expect(s.categoryId).toBe('documents');
    s = visit(s, 'documents', '?doc=n/a', true, 'Other');
    expect(s.tabs).toHaveLength(2);
    expect(s.docs.d1!.title).toBe('A');
    expect(activeTab(s, 'documents', '?doc=n/a')).toBe('doc:d1');
    expect(activeTab(s, 'documents', '?category=n')).toBe('documents');
    expect(urlFor(s, 'doc:d2')).toBe('/documents?doc=n/b');
  });
  it('takes a malformed address as the list', () => {
    expect(docFromUrl('documents', '?doc=nope')).toBeNull();
    expect(docFromUrl('memory', '?doc=n/a')).toBeNull();
    expect(visit(EMPTY_SHELL, 'documents', '?doc=nope', true).tabs).toEqual(['documents']);
  });
  it('survives a reload and drops broken entries', () => {
    const s = two();
    expect(parseShell(JSON.stringify(s))).toMatchObject({ tabs: s.tabs, docs: s.docs });
    const raw = JSON.stringify({ tabs: ['doc:d1', 'doc:x', 'doc:'], docs: { d1: { ref: 'bad' } } });
    expect(parseShell(raw)).toMatchObject({ tabs: [], docs: {} });
  });
  it('drops the old side panel address of the list', () => {
    const raw = JSON.stringify({ tabs: ['documents'], queries: { documents: '?doc=n%2Fa' } });
    expect(parseShell(raw)).toMatchObject({ tabs: ['documents'], queries: {} });
  });
  it('shows documents as item views and keeps them through a change of the shell', () => {
    const s = two();
    const shown = toShellState(s, 'doc:d1');
    expect(shown.tabs![0]).toEqual({ id: 'doc:d1', view: { type: 'item', id: 'd1', panel: 'documents', title: 'A' } });
    expect(fromShellState(s, state(shown))).toMatchObject({ active: 'doc:d1', shell: { tabs: s.tabs, docs: s.docs } });
    expect(fromShellState(s, state({ ...shown, tabs: shown.tabs!.slice(1) })).shell.docs).toEqual({ d2: { ref: 'n/b' } });
  });
  it('closes towards the left neighbour', () => {
    expect(closeDoc(two(), 'd2')).toMatchObject({ left: 'doc:d1', shell: { tabs: ['doc:d1'] } });
    expect(closeDoc(two(), 'd1').left).toBeNull();
  });
  it('follows a move, and merges with a tab already there', () => {
    const moved = updateDoc(two(), 'd1', { ref: 'm/a' });
    expect(moved.shell.docs.d1).toEqual({ ref: 'm/a', title: 'A' });
    const merged = updateDoc(two(), 'd1', { ref: 'n/b' });
    expect(merged).toMatchObject({ duplicate: 'doc:d2', shell: { tabs: ['doc:d2'] } });
  });
});

describe('saved sidebar heights', () => {
  it('drops the old fixed default, so the categories fit', () => {
    expect(parseShell(JSON.stringify({ categoriesHeight: 180 })).categoriesHeight).toBeUndefined();
    expect(parseShell(JSON.stringify({ categoriesHeight: 181 })).categoriesHeight).toBe(181);
  });
});

describe('flows', () => {
  const open = () => visit(visit(EMPTY_SHELL, 'workflows', '', true), 'workflows', '?flow=INC-1', true, 'Incident');

  it('opens a flow in a tab of its own, named after it, beside the list', () => {
    const s = open();
    expect(s.tabs).toEqual(['workflows', 'doc:f1']);
    expect(s.docs.f1).toEqual({ ref: 'INC-1', title: 'Incident', kind: 'flow' });
    expect(s.categoryId).toBe('flows');
    expect(activeTab(s, 'workflows', '?flow=INC-1')).toBe('doc:f1');
    expect(activeTab(s, 'workflows', '?category=ops')).toBe('workflows');
    expect(urlFor(s, 'doc:f1')).toBe('/workflows?flow=INC-1');
    expect(toShellState(s, 'doc:f1').tabs![1]!.view).toEqual({ type: 'item', id: 'f1', panel: 'workflows', title: 'Incident' });
    expect(parseShell(JSON.stringify(s))).toMatchObject({ tabs: s.tabs, docs: s.docs });
  });
  it('keeps documents and flows apart, even with the same address text', () => {
    const s = visit(open(), 'documents', '?doc=n/a', true);
    expect(s.tabs).toEqual(['workflows', 'doc:f1', 'doc:d2']);
    expect(updateDoc(s, 'f1', { ref: 'n/a' }).duplicate).toBeNull();
  });
  it('sends the old runs tab to the runs screen', () => {
    expect(redirectFor('/workflows', '?tab=runs')).toBe('/workflows/runs');
    expect(redirectFor('/Workflows/', '?tab=runs&run=a')).toBe('/workflows/runs?run=a');
    expect(redirectFor('/workflows', '?flow=INC-1')).toBeNull();
    expect(redirectFor('/documents', '?tab=runs')).toBeNull();
  });
  it('accepts the state saved with the single Flows screen', () => {
    const runs = parseShell(JSON.stringify({ tabs: ['workflows'], queries: { workflows: '?tab=runs' }, categoryId: 'flows' }));
    expect(runs).toMatchObject({ tabs: ['runs'], queries: {}, categoryId: 'flows' });
    const flow = parseShell(JSON.stringify({ tabs: ['workflows'], queries: { workflows: '?flow=INC-1' } }));
    expect(flow).toMatchObject({ tabs: ['workflows'], queries: {} });
  });
});

describe('groups, once a tab of the users screen', () => {
  it('sends the old addresses to their own screen', () => {
    expect(redirectFor('/admin', '?tab=groups')).toBe('/admin/groups');
    expect(redirectFor('/admin/', '?tab=groups&group=eng')).toBe('/admin/groups?group=eng');
    expect(redirectFor('/admin', '?group=eng')).toBe('/admin/groups?group=eng');
    expect(redirectFor('/admin', '?user=ana')).toBeNull();
    expect(redirectFor('/admin', '')).toBeNull();
    expect(redirectFor('/admin/groups', '?group=eng')).toBeNull();
  });
  it('moves a saved users tab that was showing them', () => {
    const old = parseShell(JSON.stringify({ tabs: ['users', 'logs'], queries: { users: '?tab=groups&group=eng' }, categoryId: 'admin' }));
    expect(old).toMatchObject({ tabs: ['groups', 'logs'], queries: { groups: '?group=eng' }, categoryId: 'admin' });
    const users = parseShell(JSON.stringify({ tabs: ['users'], queries: { users: '?user=ana' } }));
    expect(users).toMatchObject({ tabs: ['users'], queries: { users: '?user=ana' } });
  });
});

describe('the account tab', () => {
  const host = { host: 'users', title: 'My account' };

  it('is open to everybody and moves no category', () => {
    expect(allowedPanels(() => false, false)).toEqual(['account']);
    const s = visit({ ...EMPTY_SHELL, categoryId: 'memory' }, 'account', '', true);
    expect(s).toMatchObject({ tabs: ['account'], categoryId: 'memory' });
    expect(urlFor(s, 'account')).toBe('/account');
  });

  it('is an item of the shell, which follows its host panel without moving ours', () => {
    const s = visit({ ...EMPTY_SHELL, categoryId: 'memory' }, 'account', '', true);
    const shown = toShellState(s, 'account', host);
    expect(shown.tabs).toEqual([{ id: 'account', view: { type: 'item', id: 'account', panel: 'users', title: 'My account' } }]);
    const activated = fromShellState(s, { ...shown, categoryId: 'admin' } as ShellState, null);
    expect(activated).toMatchObject({ active: 'account', shell: { tabs: ['account'], categoryId: 'memory' } });
    // Picking a category while on the tab is still the person's choice.
    expect(fromShellState(s, { ...shown, categoryId: 'admin' } as ShellState, 'account').shell.categoryId).toBe('admin');
    expect(parseShell(JSON.stringify(s)).tabs).toEqual(['account']);
  });
});

describe('the tab of a new document', () => {
  it('has an address, belongs to Documents and keeps out of the sidebar list', () => {
    expect(panelFromPath('/documents/new')).toBe('newDocument');
    expect(categoryOf('newDocument')).toBe('documents');
    const shell = visit(EMPTY_SHELL, 'newDocument', '', true);
    const state = toShellState(shell, 'newDocument', { host: 'contexts', title: '', newDocument: 'New document' });
    expect(state.tabs![0]!.view).toMatchObject({ type: 'item', id: 'newDocument', panel: 'documents', title: 'New document' });
  });
});

describe('project tabs', () => {
  it('opens a project in a tab of its own and remembers it', () => {
    let s = visit(EMPTY_SHELL, 'projects', '?project=web', true, 'Web');
    expect(s.categoryId).toBe('planner');
    expect(s.tabs).toEqual(['doc:p1']);
    expect(s.docs.p1).toEqual({ ref: 'web', title: 'Web', kind: 'project' });
    expect(urlFor(s, 'doc:p1')).toBe('/projects?project=web');
    s = visit(s, 'projects', '?project=web', true);
    expect(s.tabs).toEqual(['doc:p1']);
    expect(activeTab(s, 'projects', '?project=web')).toBe('doc:p1');
    expect(parseShell(JSON.stringify(s))).toMatchObject({ tabs: ['doc:p1'], docs: { p1: { ref: 'web', kind: 'project' } } });
  });
});

describe('schedules', () => {
  it('are for administrators only, in a category of their own', () => {
    expect(allowedPanels(() => true, false)).not.toContain('schedules');
    expect(allowedPanels(() => true, false)).not.toContain('scripts');
    expect(allowedPanels(() => false, true)).toEqual(expect.arrayContaining(['schedules', 'scripts']));
    expect(categoryOf('schedules')).toBe('schedules');
    expect(categoryOf('scripts')).toBe('schedules');
  });
  it('are written in tabs of their own', () => {
    const shell = visit(EMPTY_SHELL, 'schedules', '?edit=new', true);
    expect(shell.tabs).toEqual(['doc:s1']);
    expect(shell.docs.s1).toEqual({ ref: 'new', kind: 'schedule' });
    expect(urlFor(shell, 'doc:s1')).toBe('/schedules?edit=new');
    expect(activeTab(shell, 'schedules', '?edit=new')).toBe('doc:s1');
    expect(parseShell(JSON.stringify(shell)).tabs).toEqual(['doc:s1']);
  });
});
