// The Contexts screen as pure functions: counts from /memory/stats, filtering and sorting.
import type { Context } from './memories';

export type StatusCount = { context: string; status: string; count: number };
export type ContextRow = Context & { active: number; superseded: number; archived: number };
export type ContextSortKey = 'name' | 'kind' | 'active' | 'weight' | 'created' | 'archived_at';
export type ContextSort = { key: ContextSortKey; direction: 'ascending' | 'descending' };

export function contextRows(contexts: Context[], counts: StatusCount[]): ContextRow[] {
  const by = new Map(counts.map((r) => [`${r.context}\n${r.status}`, r.count]));
  const count = (slug: string, status: string) => by.get(`${slug}\n${status}`) ?? 0;
  return contexts.map((c) => ({ ...c, active: count(c.slug, 'active'), superseded: count(c.slug, 'superseded'), archived: count(c.slug, 'archived') }));
}

const fold = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

// The type of a context is free text: agents also write it in Spanish.
const KIND_ALIASES: Record<string, string> = { proyecto: 'project', dominio: 'domain', persona: 'person', organizacion: 'org', organization: 'org' };

/** One name for the ways of writing a type; an unknown one stays as it is, in lower case. */
export const canonicalKind = (kind: string) => {
  const folded = fold(kind.trim());
  return KIND_ALIASES[folded] ?? folded;
};

/** The types there are, each once: what the filter offers. */
export const kindsOf = (rows: Pick<ContextRow, 'kind'>[]) => [...new Set(rows.map((c) => canonicalKind(c.kind)))];

/** `search` matches name, identifier or description, ignoring case and accents. An empty `kind` is all. */
export function filterContexts(rows: ContextRow[], search: string, kind: string): ContextRow[] {
  const needle = fold(search.trim());
  return rows.filter((c) => (!kind || canonicalKind(c.kind) === kind) && (!needle || [c.name, c.slug, c.description ?? ''].some((v) => fold(v).includes(needle))));
}

/** Ties are broken by name, so the order never depends on how the rows arrived. */
export function sortContexts(rows: ContextRow[], { key, direction }: ContextSort, lang: string): ContextRow[] {
  const text = new Intl.Collator(lang, { sensitivity: 'base' });
  const sign = direction === 'ascending' ? 1 : -1;
  const compare = (a: ContextRow, b: ContextRow) =>
    // The weight bar is the share of the active memories: it orders as they do.
    key === 'active' || key === 'weight'
      ? a.active - b.active
      : key === 'created'
        ? a.created_at.localeCompare(b.created_at)
        : key === 'archived_at'
          ? (a.archived_at ?? '').localeCompare(b.archived_at ?? '')
          : text.compare(a[key], b[key]);
  return [...rows].sort((a, b) => sign * compare(a, b) || text.compare(a.name, b.name));
}

/** A new column starts with what is usually wanted: A to Z for text, the largest or newest first. */
export function nextContextSort(current: ContextSort, key: ContextSortKey): ContextSort {
  if (current.key === key) return { key, direction: current.direction === 'ascending' ? 'descending' : 'ascending' };
  return { key, direction: key === 'name' || key === 'kind' ? 'ascending' : 'descending' };
}
