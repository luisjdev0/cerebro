// Two-way connections: the person's accounts at Google, Microsoft and CalDAV servers, and the return from
// a provider sign-in. Passwords and codes are only ever held in memory; the one exception is the code of
// a return, kept in sessionStorage until it is used so that signing in again does not lose it.
import { api, ApiError } from './api';
import type { CalendarRow, ConnectedKind, SyncMode } from './calendar';

const BASE = '/calendar';
const enc = encodeURIComponent;

export const RETURN_PATH = '/calendar/connect';
export type OAuthProvider = Exclude<ConnectedKind, 'caldav'>;

export type ProviderInfo = {
  provider: ConnectedKind;
  name: string;
  available: boolean;
  connect: 'oauth' | 'password';
  redirect_mode: 'auto' | 'paste' | null;
};

export type Connection = {
  id: string;
  provider: ConnectedKind;
  account: string;
  server_host: string | null;
  status: 'ok' | 'reauth';
  error: string | null;
  calendars: number;
};

export type RemoteCalendar = { remote_id: string; name: string; color: string | null; writable: boolean; calendar_id: string | null };

export type OAuthStart = { authorization_url: string; state: string; redirect_uri: string; mode: 'auto' | 'paste'; expires_at: string };

export const listProviders = () => api<{ items: ProviderInfo[] }>(`${BASE}/providers`).then((r) => r.items);
export const listConnections = () => api<{ items: Connection[] }>(`${BASE}/connections`).then((r) => r.items);
export const startOAuth = (provider: OAuthProvider) => api<OAuthStart>(`${BASE}/connections/oauth/start`, { method: 'POST', json: { provider } });
export const completeOAuth = (body: { code: string; state: string } | { callback_url: string }) =>
  api<Connection>(`${BASE}/connections/oauth/complete`, { method: 'POST', json: body });
export const connectCalDav = (body: { server_url: string; username: string; password: string }) =>
  api<Connection>(`${BASE}/connections/caldav`, { method: 'POST', json: body });
export const remoteCalendars = (id: string) => api<{ items: RemoteCalendar[] }>(`${BASE}/connections/${enc(id)}/calendars`).then((r) => r.items);
export const addRemoteCalendar = (id: string, body: { remote_id: string; sync_mode?: SyncMode; color?: string }) =>
  api<CalendarRow>(`${BASE}/connections/${enc(id)}/calendars`, { method: 'POST', json: body });
export const syncConnection = (id: string) => api<Connection>(`${BASE}/connections/${enc(id)}/sync`, { method: 'POST' });
export const disconnect = (id: string) => api<unknown>(`${BASE}/connections/${enc(id)}`, { method: 'DELETE' });

/** A calendar the account cannot write is read-only whatever was asked. */
export const addMode = (calendar: Pick<RemoteCalendar, 'writable'>, wanted: SyncMode): SyncMode => (calendar.writable ? wanted : 'read_only');

/** The refusal of switching to read-only while changes are waiting to be sent. */
export const isUnsent = (e: unknown): boolean => e instanceof ApiError && e.status === 409 && /not sent yet/.test(e.message);

// --------------------------------------------------------------------------- the return of a sign-in

export type OAuthReturn = { code: string | null; state: string | null; error: string | null };

export const RETURN_KEY = 'cerebro.calendar.return';
let pending: OAuthReturn | null = null;

export function parseReturn(hash: string): OAuthReturn | null {
  const params = new URLSearchParams(hash.replace(/^#/, ''));
  const found = { code: params.get('code'), state: params.get('state'), error: params.get('error') };
  return found.code || found.error ? found : null;
}

/**
 * Takes the code out of the address before anything else runs: it must not stay in the history, nor be
 * lost if the person has to sign in first.
 */
export function captureReturn(win: Pick<Window, 'location' | 'history' | 'sessionStorage'> = window): void {
  const { pathname, hash } = win.location;
  if (pathname.toLowerCase().replace(/\/+$/, '') !== RETURN_PATH || !hash) return;
  win.history.replaceState(null, '', pathname);
  pending = parseReturn(hash);
  try {
    if (pending) win.sessionStorage.setItem(RETURN_KEY, JSON.stringify(pending));
  } catch {
    /* it stays in memory */
  }
}

export function readReturn(win: Pick<Window, 'sessionStorage'> = window): OAuthReturn | null {
  if (pending) return pending;
  try {
    return JSON.parse(win.sessionStorage.getItem(RETURN_KEY) ?? 'null') as OAuthReturn | null;
  } catch {
    return null;
  }
}

export function clearReturn(win: Pick<Window, 'sessionStorage'> = window): void {
  pending = null;
  try {
    win.sessionStorage.removeItem(RETURN_KEY);
  } catch {
    /* nothing was kept */
  }
}

// --------------------------------------------------------------------------- what to add them with

/** How the next calendars are added; kept for the trip to the provider and back. Nothing secret. */
export type AddWith = { mode: SyncMode; color: string };
export const ADD_WITH: AddWith = { mode: 'two_way', color: '#16a34a' };
const ADD_KEY = 'cerebro.calendar.addWith';

export function loadAddWith(): AddWith {
  try {
    const value = JSON.parse(sessionStorage.getItem(ADD_KEY) ?? 'null') as Partial<AddWith> | null;
    return {
      mode: value?.mode === 'read_only' ? 'read_only' : ADD_WITH.mode,
      color: typeof value?.color === 'string' && /^#[0-9a-f]{6}$/i.test(value.color) ? value.color : ADD_WITH.color,
    };
  } catch {
    return ADD_WITH;
  }
}

export function saveAddWith(value: AddWith): void {
  try {
    sessionStorage.setItem(ADD_KEY, JSON.stringify(value));
  } catch {
    /* the defaults then */
  }
}
