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

export const THEME_KEY = 'cerebro.themePreference';
export const LANG_KEY = 'cerebro.langPreference';
export const WEEK_KEY = 'cerebro.weekStart';
// Earlier versions saved the detected theme and language as if they had been chosen, so what is
// there cannot be trusted: everybody starts on 'system' and these are removed.
const LEGACY_KEYS = ['cerebro.theme', 'cerebro.lang'];
const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';
// Long enough for the fallback cross-fade in index.css to finish.
const FADE_MS = 300;
const DARK_QUERY = '(prefers-color-scheme: dark)';

export const parseThemePreference = (raw: string | null): ThemePreference => (raw === 'light' || raw === 'dark' ? raw : 'system');

export const parseLangPreference = (raw: string | null): LangPreference => (raw === 'en' || raw === 'es' ? raw : 'system');

export type WeekStart = 'monday' | 'sunday';

export const parseWeekStart = (raw: string | null): WeekStart => (raw === 'sunday' ? 'sunday' : 'monday');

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

try {
  LEGACY_KEYS.forEach((key) => localStorage.removeItem(key));
} catch {
  /* storage unavailable: nothing to clean */
}

// Kept in memory too, so the choice still applies when storage is unavailable.
let themePreference = parseThemePreference(read(THEME_KEY));
let langPreference = parseLangPreference(read(LANG_KEY));
let weekStartPreference = parseWeekStart(read(WEEK_KEY));
const listeners = new Set<() => void>();

const systemDark = () => typeof window !== 'undefined' && (window.matchMedia?.(DARK_QUERY).matches ?? false);
const browserLang = () => (typeof navigator === 'undefined' ? undefined : (navigator.languages?.[0] ?? navigator.language));

export const getThemePreference = (): ThemePreference => themePreference;
export const getLangPreference = (): LangPreference => langPreference;
export const getTheme = (): Theme => resolveTheme(themePreference, systemDark());
export const getLang = (): Lang => resolveLang(langPreference, browserLang());

export const getWeekStart = (): WeekStart => weekStartPreference;

export function subscribePreferences(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

// The theme last asked for. A view transition swaps the class later, so the class itself would lag.
let painted: Theme | undefined;
let fadeTimer: ReturnType<typeof setTimeout> | undefined;

const paintListeners = new Set<() => void>();

/** The theme on screen right now: it changes inside the cross-fade, not when it is asked for. */
export const getPaintedTheme = (): Theme => (document.documentElement.classList.contains('dark') ? 'dark' : 'light');

/** Called while the theme is being swapped, so what React draws from it can change in the same frame. */
export function subscribePaint(listener: () => void): () => void {
  paintListeners.add(listener);
  return () => void paintListeners.delete(listener);
}

/** Puts the theme on the root element, cross-fading when it changes under the person's eyes. */
function applyTheme(): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  const before = painted ?? (root.classList.contains('dark') ? 'dark' : 'light');
  painted = getTheme();
  // Reads the latest choice, so quick successive changes end on the last one.
  const swap = () => {
    root.classList.toggle('dark', getTheme() === 'dark');
    paintListeners.forEach((l) => l());
  };
  if (before === painted || window.matchMedia?.(REDUCED_MOTION_QUERY).matches) return swap();
  if (document.startViewTransition) {
    // Rejects when the browser skips the animation (hidden tab, a newer change): the swap still ran.
    document.startViewTransition(swap).ready.catch(() => {});
    return;
  }
  root.classList.add('theme-fade');
  swap();
  clearTimeout(fadeTimer);
  fadeTimer = setTimeout(() => root.classList.remove('theme-fade'), FADE_MS);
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

export function setWeekStart(next: WeekStart): void {
  weekStartPreference = next;
  write(WEEK_KEY, next);
  changed();
}

/** Applies the theme and reacts to the system (and to other tabs) while the portal is open. */
export function startPreferences(): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key !== null && e.key !== THEME_KEY && e.key !== LANG_KEY && e.key !== WEEK_KEY) return;
    themePreference = parseThemePreference(read(THEME_KEY));
    langPreference = parseLangPreference(read(LANG_KEY));
    weekStartPreference = parseWeekStart(read(WEEK_KEY));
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
export const useWeekStart = (): WeekStart => useSyncExternalStore(subscribePreferences, getWeekStart);
/** The first day of the week as date pickers count it: 0 is Sunday. */
export const useFirstWeekday = (): 0 | 1 => (useWeekStart() === 'sunday' ? 0 : 1);
