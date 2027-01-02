import { describe, expect, it } from 'vitest';
import { ApiError } from './api';
import { syncState } from './calendar';
import { addMode, captureReturn, clearReturn, isUnsent, parseReturn, readReturn, RETURN_KEY } from './calendarSync';

function fakeWindow(pathname: string, hash: string) {
  const stored = new Map<string, string>();
  const replaced: string[] = [];
  return {
    stored,
    replaced,
    location: { pathname, hash } as Location,
    history: { replaceState: (_: unknown, __: string, url: string) => void replaced.push(url) } as unknown as History,
    sessionStorage: {
      getItem: (k: string) => stored.get(k) ?? null,
      setItem: (k: string, v: string) => void stored.set(k, v),
      removeItem: (k: string) => void stored.delete(k),
    } as unknown as Storage,
  };
}

describe('return of a provider sign-in', () => {
  it('reads code, state and error from the fragment', () => {
    expect(parseReturn('#code=a%2Fb&state=s')).toEqual({ code: 'a/b', state: 's', error: null });
    expect(parseReturn('#error=access_denied&state=s')).toEqual({ code: null, state: 's', error: 'access_denied' });
    expect(parseReturn('#state=s')).toBeNull();
    expect(parseReturn('')).toBeNull();
  });

  it('takes the code out of the address at once and keeps it until it is cleared', () => {
    const win = fakeWindow('/calendar/connect', '#code=c&state=s');
    captureReturn(win);
    expect(win.replaced).toEqual(['/calendar/connect']);
    expect(JSON.parse(win.stored.get(RETURN_KEY)!)).toEqual({ code: 'c', state: 's', error: null });
    expect(readReturn(win)?.code).toBe('c');
    clearReturn(win);
    expect(win.stored.size).toBe(0);
    expect(readReturn(win)).toBeNull();
  });

  it('leaves other addresses alone', () => {
    const win = fakeWindow('/calendar', '#code=c&state=s');
    captureReturn(win);
    expect(win.replaced).toEqual([]);
    expect(win.stored.size).toBe(0);
  });
});

describe('synchronisation', () => {
  it('is read-only where the account cannot write', () => {
    expect(addMode({ writable: false }, 'two_way')).toBe('read_only');
    expect(addMode({ writable: true }, 'two_way')).toBe('two_way');
    expect(addMode({ writable: true }, 'read_only')).toBe('read_only');
  });

  it('knows the refusal that asks to discard changes', () => {
    expect(isUnsent(new ApiError(409, '2 changes are not sent yet: synchronize first, or set discard_pending'))).toBe(true);
    expect(isUnsent(new ApiError(409, 'it is being synchronized; try again shortly'))).toBe(false);
  });

  it('asks to reconnect before anything else', () => {
    expect(syncState({ sync_error: 'x', last_sync_at: null, needs_reconnect: true })).toBe('reauth');
    expect(syncState({ sync_error: 'x', last_sync_at: null, needs_reconnect: false })).toBe('error');
  });
});
