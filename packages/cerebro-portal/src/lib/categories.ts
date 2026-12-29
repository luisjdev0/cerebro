// The Categories screen: each document category with what it holds, filtered and sorted.
import type { Category } from './documents';

export type CategoryRow = Category & { documents: number; updated: string | null };
export type CategorySortKey = 'name' | 'documents' | 'updated';
export type CategorySort = { key: CategorySortKey; direction: 'ascending' | 'descending' };
export type Visibility = '' | 'visible' | 'hidden';

export function filterCategories(rows: CategoryRow[], search: string, visibility: Visibility): CategoryRow[] {
  const needle = search.trim().toLowerCase();
  return rows.filter(
    (c) =>
      (!visibility || c.hidden === (visibility === 'hidden')) &&
      (!needle || [c.name, c.slug, c.description ?? ''].some((text) => text.toLowerCase().includes(needle))),
  );
}

export function sortCategories(rows: CategoryRow[], { key, direction }: CategorySort, lang: string): CategoryRow[] {
  const sign = direction === 'ascending' ? 1 : -1;
  const byName = (a: CategoryRow, b: CategoryRow) => a.name.localeCompare(b.name, lang);
  return [...rows].sort((a, b) => {
    const order =
      key === 'name' ? byName(a, b) : key === 'documents' ? a.documents - b.documents : (a.updated ?? '').localeCompare(b.updated ?? '');
    return order * sign || byName(a, b);
  });
}

/** Names start A to Z, numbers and dates start with the largest; the same column again turns around. */
export function nextCategorySort(current: CategorySort, key: CategorySortKey): CategorySort {
  if (current.key === key) return { key, direction: current.direction === 'ascending' ? 'descending' : 'ascending' };
  return { key, direction: key === 'name' ? 'ascending' : 'descending' };
}
