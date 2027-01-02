import { describe, expect, it } from 'vitest';
import { filterCategories, nextCategorySort, sortCategories, type CategoryRow } from './categories';

const row = (slug: string, patch: Partial<CategoryRow> = {}): CategoryRow => ({
  id: slug, slug, name: slug, description: null, hidden: false, locked: false, documents: 0, updated: null, ...patch,
});
const rows = [row('b', { documents: 2, updated: '2026-02-01' }), row('a', { hidden: true }), row('c', { documents: 5, description: 'Runbooks' })];
const slugs = (list: CategoryRow[]) => list.map((c) => c.slug);

describe('categories', () => {
  it('filters by text and visibility', () => {
    expect(slugs(filterCategories(rows, 'runb', ''))).toEqual(['c']);
    expect(slugs(filterCategories(rows, '', 'hidden'))).toEqual(['a']);
    expect(slugs(filterCategories(rows, '', 'visible'))).toEqual(['b', 'c']);
  });
  it('sorts, breaking ties by name', () => {
    expect(slugs(sortCategories(rows, { key: 'documents', direction: 'descending' }, 'en'))).toEqual(['c', 'b', 'a']);
    expect(slugs(sortCategories(rows, { key: 'updated', direction: 'descending' }, 'en'))).toEqual(['b', 'a', 'c']);
    expect(slugs(sortCategories(rows, { key: 'weight', direction: 'ascending' }, 'en'))).toEqual(['a', 'b', 'c']);
    expect(slugs(sortCategories(rows, { key: 'weight', direction: 'descending' }, 'en'))).toEqual(['c', 'b', 'a']);
    expect(nextCategorySort({ key: 'name', direction: 'ascending' }, 'name').direction).toBe('descending');
    expect(nextCategorySort({ key: 'name', direction: 'ascending' }, 'documents').direction).toBe('descending');
  });
});
