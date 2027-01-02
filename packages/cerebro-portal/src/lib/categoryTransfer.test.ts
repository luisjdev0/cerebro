import { afterEach, describe, expect, it, vi } from 'vitest';
import { exportCategory, importCategory, importCount, importPath, type ImportReport } from './categoryTransfer';

afterEach(() => vi.unstubAllGlobals());

const storage = () => vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => {}, removeItem: () => {} });

describe('importPath', () => {
  it('leaves out what was not typed, so the file decides', () => {
    expect(importPath('docs', { existing: 'skip' }, true)).toBe('/docs/categories/import?existing=skip&dry_run=true');
    expect(importPath('docs', { slug: null, name: null, existing: 'replace' }, false)).toBe('/docs/categories/import?existing=replace&dry_run=false');
  });
  it('sends what was typed, empty included', () => {
    expect(importPath('docs', { slug: 'a b', name: '', existing: 'skip' }, false)).toBe('/docs/categories/import?existing=skip&dry_run=false&slug=a+b&name=');
  });
  it('sends a code only for flows', () => {
    expect(importPath('flows', { code: 'OPS', existing: 'skip' }, true)).toContain('&code=OPS');
    expect(importPath('docs', { code: 'OPS', existing: 'skip' }, true)).not.toContain('code=');
  });
});

describe('importCategory', () => {
  it('posts the file itself as the body', async () => {
    storage();
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ create: 1 }), { status: 200 }));
    vi.stubGlobal('fetch', fetch);
    const file = new Blob(['PK']);
    await importCategory('flows', file, { existing: 'skip' }, true);
    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe('/api/flows/categories/import?existing=skip&dry_run=true');
    expect(init.method).toBe('POST');
    expect(init.body).toBe(file);
    expect(new Headers(init.headers).get('Content-Type')).toBe('application/zip');
  });
});

describe('exportCategory', () => {
  it('reports what the service says when it refuses', async () => {
    storage();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'too big' }), { status: 413 })));
    await expect(exportCategory('docs', 'guides')).rejects.toMatchObject({ status: 413, message: 'too big' });
  });
});

describe('importCount', () => {
  it('counts what is written: new and replaced', () => {
    expect(importCount({ create: 2, replace: 3, skip: 5, reject: 1 } as ImportReport)).toBe(5);
  });
});
