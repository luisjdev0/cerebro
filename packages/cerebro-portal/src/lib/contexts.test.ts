import { describe, expect, it } from 'vitest';
import { contextRows, filterContexts, nextContextSort, sortContexts, canonicalKind, kindsOf } from './contexts';

const context = (slug: string, name: string, kind: string, created_at: string, description: string | null = null) => ({ slug, name, kind, created_at, description });
const rows = contextRows(
  [context('salud', 'Salud', 'domain', '2026-01-02', 'Médico y ejercicio'), context('web', 'Acme web', 'project', '2026-03-01'), context('ana', 'Ana', 'person', '2026-02-01')],
  [
    { context: 'salud', status: 'active', count: 3 },
    { context: 'salud', status: 'archived', count: 1 },
    { context: 'web', status: 'active', count: 7 },
    { context: 'web', status: 'superseded', count: 2 },
    { context: 'gone', status: 'active', count: 9 },
  ],
);
const slugs = (r: typeof rows) => r.map((c) => c.slug);

describe('contexts', () => {
  it('counts per status and leaves empty contexts at zero', () => {
    expect(rows[0]).toMatchObject({ active: 3, superseded: 0, archived: 1 });
    expect(rows[1]).toMatchObject({ active: 7, superseded: 2, archived: 0 });
    expect(rows[2]).toMatchObject({ active: 0, superseded: 0, archived: 0 });
  });
  it('searches name, identifier and description without case or accents, by kind', () => {
    expect(slugs(filterContexts(rows, 'MEDICO', ''))).toEqual(['salud']);
    expect(slugs(filterContexts(rows, 'web', ''))).toEqual(['web']);
    expect(slugs(filterContexts(rows, '', 'person'))).toEqual(['ana']);
    expect(filterContexts(rows, 'ana', 'project')).toEqual([]);
  });
  it('sorts by each column', () => {
    expect(slugs(sortContexts(rows, { key: 'active', direction: 'descending' }, 'en'))).toEqual(['web', 'salud', 'ana']);
    expect(slugs(sortContexts(rows, { key: 'name', direction: 'ascending' }, 'en'))).toEqual(['web', 'ana', 'salud']);
    expect(slugs(sortContexts(rows, { key: 'created', direction: 'ascending' }, 'en'))).toEqual(['salud', 'ana', 'web']);
    expect(slugs(sortContexts(rows, { key: 'kind', direction: 'ascending' }, 'en'))).toEqual(['salud', 'ana', 'web']);
  });
  it('sorts the weight column as the memories it stands for, both ways', () => {
    expect(slugs(sortContexts(rows, { key: 'weight', direction: 'descending' }, 'en'))).toEqual(['web', 'salud', 'ana']);
    expect(slugs(sortContexts(rows, { key: 'weight', direction: 'ascending' }, 'en'))).toEqual(['ana', 'salud', 'web']);
    expect(nextContextSort({ key: 'name', direction: 'ascending' }, 'weight').direction).toBe('descending');
  });
  it('flips the sorted column and picks a sensible start for a new one', () => {
    const byActive = { key: 'active', direction: 'descending' } as const;
    expect(nextContextSort(byActive, 'active').direction).toBe('ascending');
    expect(nextContextSort(byActive, 'name').direction).toBe('ascending');
    expect(nextContextSort(byActive, 'created').direction).toBe('descending');
  });
});

describe('context types', () => {
  it('reads Spanish and English spellings as one type', () => {
    const rows = [{ kind: 'proyecto' }, { kind: 'Project' }, { kind: 'Organización' }, { kind: 'perfil' }];
    expect(kindsOf(rows)).toEqual(['project', 'org', 'perfil']);
    expect(canonicalKind('dominio')).toBe('domain');
  });
});
