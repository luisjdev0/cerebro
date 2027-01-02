// The pure side of the administration screens: what each list shows, and how the forms are compared.
import { MODULES, RESTRICTION_KEY, isSessionToken, type AccessLevel, type AdminUser, type ApiToken, type Group, type ModuleId, type ModuleScopes } from './admin';

export const LEVELS: AccessLevel[] = ['user', 'owner', 'admin'];

/** A service token cannot be `user`: a new one is `owner` or `admin`. */
export const SERVICE_LEVELS: AccessLevel[] = ['owner', 'admin'];

export type ScopeValue = { modules: ModuleId[]; restrictions: Partial<Record<ModuleId, string[] | null>> };

export const emptyScope = (): ScopeValue => ({ modules: [], restrictions: {} });

export function scopeFrom(allowed: ModuleId[] | null | undefined, scopes: ModuleScopes | undefined): ScopeValue {
  const restrictions: ScopeValue['restrictions'] = {};
  for (const m of MODULES) {
    const key = RESTRICTION_KEY[m];
    const list = key && scopes?.[m]?.[key];
    if (Array.isArray(list)) restrictions[m] = list;
  }
  return { modules: allowed ?? [], restrictions };
}

/** The `module_scopes` payload: only modules that are enabled AND restricted to a list. */
export function scopesPayload(v: ScopeValue): ModuleScopes {
  const out: ModuleScopes = {};
  for (const m of v.modules) {
    const list = v.restrictions[m];
    const key = RESTRICTION_KEY[m];
    if (list && key) out[m] = { [key]: list };
  }
  return out;
}

/** True when a module is enabled but restricted to an empty list (that would grant nothing). */
export const hasEmptyRestriction = (v: ScopeValue) => v.modules.some((m) => v.restrictions[m]?.length === 0);

/**
 * What a new token says about its reach: the level (service tokens only) and the modules.
 * An administrator is never limited, so nothing is sent about modules for one.
 */
export function tokenReach(kind: 'user' | 'service', level: AccessLevel | undefined, scope: ScopeValue) {
  return {
    ...(kind === 'service' ? { access_level: level } : {}),
    ...(level !== 'admin' && scope.modules.length > 0 ? { allowed_modules: scope.modules, module_scopes: scopesPayload(scope) } : {}),
  };
}

/**
 * A scope as one string, the same for the same choices in any order: drafts hold flat values. The
 * list of a module that is switched off is kept, so switching it on again brings it back.
 */
export function packScope(v: ScopeValue): string {
  const restrictions: ScopeValue['restrictions'] = {};
  for (const m of MODULES) {
    const list = v.restrictions[m];
    if (list) restrictions[m] = [...list].sort();
  }
  // A module this editor does not offer (`hooks`, which grants nothing below admin) stays as it was.
  const others = v.modules.filter((m) => !MODULES.includes(m)).sort();
  return JSON.stringify({ modules: [...MODULES.filter((m) => v.modules.includes(m)), ...others], restrictions });
}
export const unpackScope = (packed: string) => JSON.parse(packed) as ScopeValue;

/** A set of names as one string, for the same reason. */
export const packList = (list: string[]) => JSON.stringify([...list].sort());
export const unpackList = (packed: string) => JSON.parse(packed) as string[];

export const listChanges = (before: string[], after: string[]) => ({
  add: after.filter((x) => !before.includes(x)),
  remove: before.filter((x) => !after.includes(x)),
});

export type Sort = { key: string; direction: 'ascending' | 'descending' };

/** Sorts by what each key reads; equal values keep their order. */
export function sortRows<T>(rows: T[], sort: Sort, read: Record<string, (row: T) => string | number>, lang: string): T[] {
  const value = read[sort.key];
  if (!value) return rows;
  const sign = sort.direction === 'ascending' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const x = value(a);
    const y = value(b);
    return sign * (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), lang));
  });
}

const includes = (needle: string, ...texts: (string | null | undefined)[]) => {
  const n = needle.trim().toLowerCase();
  return !n || texts.some((text) => text?.toLowerCase().includes(n));
};

export type UserStatus = 'active' | 'inactive' | 'all';

export const filterUsers = (users: AdminUser[], search: string, level: AccessLevel | '', status: UserStatus) =>
  users.filter(
    (u) =>
      (status === 'all' || (status === 'active') === (u.revoked_at === null)) &&
      (!level || u.access_level === level) &&
      includes(search, u.name, u.email),
  );

export const filterGroups = (groups: Group[], search: string) => groups.filter((g) => includes(search, g.name, g.slug));

export type TokenState = 'on' | 'off' | 'revoked';

export const tokenState = (tk: Pick<ApiToken, 'revoked_at' | 'disabled_at'>): TokenState => (tk.revoked_at ? 'revoked' : tk.disabled_at ? 'off' : 'on');

export const filterTokens = (tokens: ApiToken[], search: string, state: TokenState | 'all', sessions: boolean, ownerName: (tk: ApiToken) => string) =>
  tokens.filter((tk) => (sessions || !isSessionToken(tk)) && (state === 'all' || tokenState(tk) === state) && includes(search, tk.name, ownerName(tk)));

/** Which modules are limited to a list. */
export const restrictedModules = (scopes: ModuleScopes): Partial<Record<ModuleId, boolean>> =>
  Object.fromEntries(
    MODULES.map((m) => {
      const key = RESTRICTION_KEY[m];
      return [m, !!key && Array.isArray(scopes[m]?.[key])];
    }),
  );
