import { describe, expect, it } from 'vitest';
import type { AdminUser, ApiToken, Group } from './admin';
import { emptyScope, filterGroups, filterTokens, filterUsers, hasEmptyRestriction, listChanges, packList, packScope, restrictedModules, scopeFrom, scopesPayload, sortRows, tokenReach, unpackScope } from './adminForms';

const user = (patch: Partial<AdminUser>): AdminUser => ({ id: patch.name ?? 'x', name: 'x', email: null, access_level: 'user', created_at: '2026-01-01', revoked_at: null, has_password: false, groups: [], ...patch });
const token = (patch: Partial<ApiToken>): ApiToken => ({ id: patch.name ?? 'x', name: 'x', user_id: null, scopes: ['read'], access_level: 'user', allowed_modules: null, module_scopes: {}, created_at: '2026-01-01', revoked_at: null, expires_at: null, disabled_at: null, ...patch });

describe('scopes', () => {
  it('limits no administrator token', () => {
    const scope = { modules: ['docs' as const], restrictions: { docs: ['g'] } };
    expect(tokenReach('service', 'admin', scope)).toEqual({ access_level: 'admin' });
    expect(tokenReach('user', 'admin', scope)).toEqual({});
    expect(tokenReach('user', 'owner', scope)).toEqual({ allowed_modules: ['docs'], module_scopes: { docs: { categories: ['g'] } } });
  });
  it('sends only the enabled and restricted modules', () => {
    expect(scopesPayload({ modules: ['memory', 'docs'], restrictions: { memory: ['a'], docs: null, flows: ['b'] } })).toEqual({ memory: { contexts: ['a'] } });
    expect(scopeFrom(['docs'], { docs: { categories: ['g'] } })).toEqual({ modules: ['docs'], restrictions: { docs: ['g'] } });
    expect(scopeFrom(null, undefined)).toEqual(emptyScope());
  });
  it('rejects a restriction that would grant nothing', () => {
    expect(hasEmptyRestriction({ modules: ['memory'], restrictions: { memory: [] } })).toBe(true);
    expect(hasEmptyRestriction({ modules: ['docs'], restrictions: { memory: [] } })).toBe(false);
  });
  it('packs the same choices into the same string', () => {
    const a = packScope({ modules: ['flows', 'memory'], restrictions: { memory: ['b', 'a'], docs: null } });
    expect(a).toBe(packScope({ modules: ['memory', 'flows'], restrictions: { memory: ['a', 'b'] } }));
    expect(unpackScope(a)).toEqual({ modules: ['memory', 'flows'], restrictions: { memory: ['a', 'b'] } });
    expect(restrictedModules({ memory: { contexts: ['a'] } })).toMatchObject({ memory: true, docs: false });
  });
});

describe('membership', () => {
  it('compares sets and says what changed', () => {
    expect(packList(['b', 'a'])).toBe(packList(['a', 'b']));
    expect(listChanges(['a', 'b'], ['b', 'c'])).toEqual({ add: ['c'], remove: ['a'] });
  });
});

describe('lists', () => {
  const users = [user({ name: 'ana', email: 'z@x.io' }), user({ name: 'bob', access_level: 'admin' }), user({ name: 'old', revoked_at: '2026-02-01' })];

  it('filters users by text, level and status', () => {
    expect(filterUsers(users, '', '', 'active').map((u) => u.name)).toEqual(['ana', 'bob']);
    expect(filterUsers(users, 'Z@X', '', 'all').map((u) => u.name)).toEqual(['ana']);
    expect(filterUsers(users, '', 'admin', 'all').map((u) => u.name)).toEqual(['bob']);
    expect(filterUsers(users, '', '', 'inactive').map((u) => u.name)).toEqual(['old']);
  });
  it('filters groups by name or identifier', () => {
    const groups = [{ slug: 'eng', name: 'Engineering' }, { slug: 'sup', name: 'Support' }] as Group[];
    expect(filterGroups(groups, 'SUP')).toEqual([groups[1]]);
  });
  it('filters tokens by state, owner and sign-in sessions', () => {
    const tokens = [token({ name: 'a' }), token({ name: 'session:bob:ff' }), token({ name: 'off', disabled_at: '2026-02-01' }), token({ name: 'gone', revoked_at: '2026-02-01' })];
    const owner = (tk: ApiToken) => (tk.name === 'off' ? 'maria' : '');
    const names = (list: ApiToken[]) => list.map((tk) => tk.name);
    expect(names(filterTokens(tokens, '', 'all', false, owner))).toEqual(['a', 'off', 'gone']);
    expect(names(filterTokens(tokens, '', 'all', true, owner))).toContain('session:bob:ff');
    expect(names(filterTokens(tokens, '', 'revoked', false, owner))).toEqual(['gone']);
    expect(names(filterTokens(tokens, 'mar', 'all', false, owner))).toEqual(['off']);
  });
  it('sorts by the chosen column, and leaves unknown keys as they are', () => {
    const read = { name: (u: AdminUser) => u.name };
    expect(sortRows(users, { key: 'name', direction: 'descending' }, read, 'en').map((u) => u.name)).toEqual(['old', 'bob', 'ana']);
    expect(sortRows(users, { key: 'nope', direction: 'ascending' }, read, 'en')).toBe(users);
  });
});

describe('planner scopes', () => {
  // Saving a group's access once dropped its planner grant, and with it the list of projects.
  it('keeps the planner module and its projects through the form', () => {
    const scope = scopeFrom(['docs', 'planner'], { planner: { projects: ['web'] } });
    const saved = unpackScope(packScope(scope));
    expect(saved.modules).toEqual(['docs', 'planner']);
    expect(scopesPayload(saved)).toEqual({ planner: { projects: ['web'] } });
    expect(tokenReach('user', undefined, saved)).toEqual({ allowed_modules: ['docs', 'planner'], module_scopes: { planner: { projects: ['web'] } } });
    expect(restrictedModules({ planner: { projects: ['web'] } }).planner).toBe(true);
  });
});

describe('a module the editor does not offer', () => {
  it('is kept when a group is saved', () => {
    const scope = unpackScope(packScope(scopeFrom(['memory', 'hooks' as never], {})));
    expect(scope.modules).toEqual(['memory', 'hooks']);
    expect(unpackScope(packScope({ ...scope, modules: ['hooks' as never, 'docs'] })).modules).toEqual(['docs', 'hooks']);
  });
});
