// The Categories screens (documents and flows): each category with what it holds, filtered and sorted.
import type { Category } from './documents';

export type CategoryRow = Category & { documents: number; updated: string | null };
export type CategorySortKey = 'name' | 'documents' | 'flows' | 'weight' | 'updated' | 'archived_at';
export type CategorySort = { key: CategorySortKey; direction: 'ascending' | 'descending' };
export type Visibility = '' | 'visible' | 'hidden';

type Listed = { name: string; slug: string; description: string | null; hidden?: boolean };
/** `documents` or `flows`: how many of them the category holds. */
type Counted = { name: string; updated: string | null; documents?: number; flows?: number; archived_at?: string | null };

export function filterCategories<T extends Listed>(rows: T[], search: string, visibility: Visibility = ''): T[] {
  const needle = search.trim().toLowerCase();
  return rows.filter(
    (c) =>
      (!visibility || c.hidden === (visibility === 'hidden')) &&
      (!needle || [c.name, c.slug, c.description ?? ''].some((text) => text.toLowerCase().includes(needle))),
  );
}

export function sortCategories<T extends Counted>(rows: T[], { key, direction }: CategorySort, lang: string): T[] {
  const sign = direction === 'ascending' ? 1 : -1;
  const byName = (a: T, b: T) => a.name.localeCompare(b.name, lang);
  const count = (row: T) => row.documents ?? row.flows ?? 0;
  return [...rows].sort((a, b) => {
    const order =
      key === 'name'
        ? byName(a, b)
        : key === 'updated' || key === 'archived_at'
          ? (a[key] ?? '').localeCompare(b[key] ?? '')
          : count(a) - count(b);
    return order * sign || byName(a, b);
  });
}

/** Names start A to Z, numbers and dates start with the largest; the same column again turns around. */
export function nextCategorySort(current: CategorySort, key: CategorySortKey): CategorySort {
  if (current.key === key) return { key, direction: current.direction === 'ascending' ? 'descending' : 'ascending' };
  return { key, direction: key === 'name' ? 'ascending' : 'descending' };
}
