// The signed-in person's own profile and sessions: `/auth/me` and `/auth/me/sessions`.
import { createContext, useContext } from 'react';
import { api } from './api';
import type { AccessLevel } from './admin';

export type Profile = {
  name: string;
  email: string | null;
  access_level: AccessLevel;
  groups: string[];
  created_at: string | null;
  /** The master user lives in the server environment: no email, no password change. */
  master: boolean;
};

export type SessionOrigin = 'portal' | 'cli' | 'mcp';

export type AccountSession = {
  id: string;
  origin: SessionOrigin | null;
  current: boolean;
  created_at: string;
  expires_at: string | null;
};

export const getProfile = () => api<Profile>('/auth/me');
export const updateEmail = (email: string) => api<Profile>('/auth/me', { method: 'PATCH', json: { email } });
export const changePassword = (name: string, current_password: string, password: string) =>
  api<void>(`/auth/users/${encodeURIComponent(name)}/password`, { method: 'POST', json: { current_password, password } });
export const listSessions = () => api<AccountSession[]>('/auth/me/sessions');
export const closeSession = (id: string) => api<void>(`/auth/me/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' });
export const closeOtherSessions = () => api<{ closed: number }>('/auth/me/sessions', { method: 'DELETE' });

/** "12 hours", in the given language: whole minutes, hours or days, whichever reads best. */
export function timeLeft(iso: string, lang: string, now = Date.now()): string {
  const minutes = Math.max(1, Math.round((new Date(iso).getTime() - now) / 60_000));
  const [value, unit] =
    minutes < 60 ? [minutes, 'minute'] : minutes < 48 * 60 ? [Math.round(minutes / 60), 'hour'] : [Math.round(minutes / (24 * 60)), 'day'];
  return new Intl.NumberFormat(lang, { style: 'unit', unit, unitDisplay: 'long' }).format(value);
}

/** What the shell knows about the person, shared with the account page. */
export type AccountContext = {
  /** `null` until it arrives (or if it could not be loaded). */
  profile: Profile | null;
  failed: boolean;
  setProfile: (profile: Profile) => void;
  /** Signs out, asking first when a form has unsaved changes. */
  signOut: () => void;
};

export const AccountContext = createContext<AccountContext | null>(null);

export function useAccount(): AccountContext {
  const context = useContext(AccountContext);
  if (!context) throw new Error('useAccount must be used inside the shell');
  return context;
}
