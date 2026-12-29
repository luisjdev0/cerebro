import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import indexHtml from '../../index.html?raw';
import { parseLangPreference, parseThemePreference, resolveLang, resolveTheme } from './preferences';

describe('preference rules', () => {
  it('keeps stored choices and treats anything else as system', () => {
    expect(parseThemePreference('dark')).toBe('dark');
    expect(parseThemePreference('light')).toBe('light');
    expect(parseThemePreference(null)).toBe('system');
    expect(parseThemePreference('blue')).toBe('system');
    expect(parseLangPreference('es')).toBe('es');
    expect(parseLangPreference('es-CO')).toBe('es');
    expect(parseLangPreference('en-US')).toBe('en');
    expect(parseLangPreference(null)).toBe('system');
    expect(parseLangPreference('system')).toBe('system');
  });

  it('follows the system only when asked to', () => {
    expect(resolveTheme('system', true)).toBe('dark');
    expect(resolveTheme('system', false)).toBe('light');
    expect(resolveTheme('light', true)).toBe('light');
    expect(resolveLang('system', 'es-MX')).toBe('es');
    expect(resolveLang('system', 'fr-FR')).toBe('en');
    expect(resolveLang('system', undefined)).toBe('en');
    expect(resolveLang('es', 'en-US')).toBe('es');
  });
});

/** A minimal browser: storage, a switchable color scheme, a language and the root element. */
function fakeBrowser(stored: Record<string, string> = {}) {
  const data = new Map(Object.entries(stored));
  const win = new EventTarget();
  const media = Object.assign(new EventTarget(), { matches: false });
  const nav = { languages: ['en-US'], language: 'en-US' };
  const classes = new Set<string>();
  vi.stubGlobal('localStorage', { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) });
  vi.stubGlobal('window', Object.assign(win, { matchMedia: () => media }));
  vi.stubGlobal('navigator', nav);
  vi.stubGlobal('document', {
    documentElement: { classList: { toggle: (c: string, on: boolean) => void (on ? classes.add(c) : classes.delete(c)) } },
  });
  return { data, win, media, nav, isDark: () => classes.has('dark') };
}

describe('preference store', () => {
  beforeEach(() => vi.resetModules());
  afterEach(() => vi.unstubAllGlobals());

  it('defaults to system, stores nothing on its own and reacts to the system while open', async () => {
    const b = fakeBrowser();
    const p = await import('./preferences');
    const seen = vi.fn();
    p.subscribePreferences(seen);
    const stop = p.startPreferences();
    expect([p.getThemePreference(), p.getLangPreference(), p.getTheme(), p.getLang()]).toEqual(['system', 'system', 'light', 'en']);

    b.media.matches = true;
    b.media.dispatchEvent(new Event('change'));
    b.nav.languages = ['es-ES'];
    b.win.dispatchEvent(new Event('languagechange'));
    expect([p.getTheme(), p.getLang(), b.isDark()]).toEqual(['dark', 'es', true]);
    expect(seen).toHaveBeenCalledTimes(2);
    expect(b.data.size).toBe(0);
    stop();
  });

  it('an explicit choice wins over the system and survives, until system is picked again', async () => {
    const b = fakeBrowser({ 'cerebro.theme': 'dark', 'cerebro.lang': 'es' });
    const p = await import('./preferences');
    p.startPreferences();
    expect([p.getTheme(), p.getLang(), b.isDark()]).toEqual(['dark', 'es', true]);
    p.setThemePreference('system');
    p.setLangPreference('system');
    expect([p.getTheme(), p.getLang(), b.isDark()]).toEqual(['light', 'en', false]);
    expect(Object.fromEntries(b.data)).toEqual({ 'cerebro.theme': 'system', 'cerebro.lang': 'system' });
  });

  it('picks up a choice made in another tab', async () => {
    const b = fakeBrowser();
    const p = await import('./preferences');
    p.startPreferences();
    b.data.set('cerebro.theme', 'dark');
    b.win.dispatchEvent(Object.assign(new Event('storage'), { key: 'cerebro.theme' }));
    expect(b.isDark()).toBe(true);
  });
});

// The script in index.html runs before the bundle; it must paint what the store would.
describe('index.html boot script', () => {
  const script = /<script>([\s\S]*?)<\/script>/.exec(indexHtml)![1];

  it.each([null, 'light', 'dark', 'system'])('agrees with resolveTheme for a stored %s', (stored) => {
    for (const dark of [true, false]) {
      let applied = false;
      new Function('localStorage', 'window', 'document', script)(
        { getItem: () => stored },
        { matchMedia: () => ({ matches: dark }) },
        { documentElement: { classList: { toggle: (_: string, on: boolean) => (applied = on) } } },
      );
      expect(applied).toBe(resolveTheme(parseThemePreference(stored), dark) === 'dark');
    }
  });
});
