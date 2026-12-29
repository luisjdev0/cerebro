import { useSyncExternalStore } from 'react';

/**
 * The one source of truth for the theme and language preferences: the sign-in screen, the shell
 * and i18next all read and write through here. 'system' (the default) follows the browser and
 * keeps following it while the portal is open.
 *
 * The inline script in index.html repeats the theme rule so the page is painted right before
 * the bundle runs; preferences.test.ts keeps both in step.
 */

export type Lang = 'en' | 'es';
export type Theme = 'light' | 'dark';
export type ThemePreference = Theme | 'system';
export type LangPreference = Lang | 'system';

export const THEME_KEY = 'cerebro.theme';
export const LANG_KEY = 'cerebro.lang';
const DARK_QUERY = '(prefers-color-scheme: dark)';

export const parseThemePreference = (raw: string | null): ThemePreference => (raw === 'light' || raw === 'dark' ? raw : 'system');

/** Earlier versions stored whatever the detector found, region included ('es-CO'). */
export function parseLangPreference(raw: string | null): LangPreference {
  const base = raw?.toLowerCase().split('-')[0];
  return base === 'en' || base === 'es' ? base : 'system';
}

export const resolveTheme = (pref: ThemePreference, systemDark: boolean): Theme => (pref === 'system' ? (systemDark ? 'dark' : 'light') : pref);

/** Only the browser's main language counts: anything that is not Spanish is English. */
export const resolveLang = (pref: LangPreference, browserLang: string | undefined): Lang =>
  pref !== 'system' ? pref : browserLang?.toLowerCase().split('-')[0] === 'es' ? 'es' : 'en';

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable: the choice lasts until the next reload */
  }
}

// Kept in memory too, so the choice still applies when storage is unavailable.
let themePreference = parseThemePreference(read(THEME_KEY));
let langPreference = parseLangPreference(read(LANG_KEY));
const listeners = new Set<() => void>();

const systemDark = () => typeof window !== 'undefined' && (window.matchMedia?.(DARK_QUERY).matches ?? false);
const browserLang = () => (typeof navigator === 'undefined' ? undefined : (navigator.languages?.[0] ?? navigator.language));

export const getThemePreference = (): ThemePreference => themePreference;
export const getLangPreference = (): LangPreference => langPreference;
export const getTheme = (): Theme => resolveTheme(themePreference, systemDark());
export const getLang = (): Lang => resolveLang(langPreference, browserLang());

export function subscribePreferences(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

function applyTheme(): void {
  if (typeof document !== 'undefined') document.documentElement.classList.toggle('dark', getTheme() === 'dark');
}

function changed(): void {
  applyTheme();
  listeners.forEach((l) => l());
}

export function setThemePreference(next: ThemePreference): void {
  themePreference = next;
  write(THEME_KEY, next);
  changed();
}

export function setLangPreference(next: LangPreference): void {
  langPreference = next;
  write(LANG_KEY, next);
  changed();
}

/** Applies the theme and reacts to the system (and to other tabs) while the portal is open. */
export function startPreferences(): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key !== null && e.key !== THEME_KEY && e.key !== LANG_KEY) return;
    themePreference = parseThemePreference(read(THEME_KEY));
    langPreference = parseLangPreference(read(LANG_KEY));
    changed();
  };
  const media = window.matchMedia?.(DARK_QUERY);
  media?.addEventListener('change', changed);
  window.addEventListener('languagechange', changed);
  window.addEventListener('storage', onStorage);
  applyTheme();
  return () => {
    media?.removeEventListener('change', changed);
    window.removeEventListener('languagechange', changed);
    window.removeEventListener('storage', onStorage);
  };
}

export const useTheme = (): Theme => useSyncExternalStore(subscribePreferences, getTheme);
export const useThemePreference = (): ThemePreference => useSyncExternalStore(subscribePreferences, getThemePreference);
export const useLangPreference = (): LangPreference => useSyncExternalStore(subscribePreferences, getLangPreference);
