import { api } from './api';
import type { StatusCount } from './contexts';

export type MemoryType = 'semantic' | 'episodic' | 'procedural' | 'decision';
export type MemoryStatus = 'active' | 'superseded' | 'archived';
export const MEMORY_TYPES: MemoryType[] = ['semantic', 'episodic', 'procedural', 'decision'];
export const MEMORY_STATUSES: MemoryStatus[] = ['active', 'superseded', 'archived'];

export type Memory = {
  id: string;
  context: string;
  type: MemoryType | string;
  title: string;
  content: string;
  importance: number;
  confidence: number;
  source: string | null;
  status: MemoryStatus | string;
  superseded_by: string | null;
  occurred_at: string | null;
  created_at: string;
  updated_at: string;
  /** When a short-term memory stops showing; null or absent: permanent. */
  expires_at?: string | null;
  score?: number;
};
export type Context = {
  slug: string;
  name: string;
  kind: string;
  description: string | null;
  created_at: string;
  archived_at?: string | null;
  /** When a temporary context starts counting as archived; null or absent: permanent. */
  expires_at?: string | null;
};
/** How the API takes an expiry: days from now or an exact moment; a null one makes it permanent. */
export type Expiry = { expires_in_days?: number | null; expires_at?: string | null };
export type Related = { relation: string; direction: 'outgoing' | 'incoming' | string; note: string | null; virtual: boolean; memory: Memory };

export type SortKey = 'created_at' | 'updated_at' | 'importance' | 'title' | 'type' | 'context' | 'expires_at';
export type ListParams = {
  context?: string;
  type?: string;
  status?: MemoryStatus | 'all';
  sort: SortKey;
  order: 'asc' | 'desc';
  limit: number;
  offset: number;
};

function qs(params: Record<string, string | number | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') u.set(k, String(v));
  return u.toString();
}

export const listMemories = (p: ListParams) =>
  api<{ items: Memory[]; total: number }>(`/memory/memories?${qs({ ...p })}`);

/** Semantic search. Without a context it searches everywhere (`scope=all`), so the
 *  Context Engine never answers with a disambiguation prompt the table cannot show. */
export const searchMemories = (q: string, opts: { context?: string; type?: string; limit?: number }) =>
  api<{ results: Memory[] }>(
    `/memory/memories/search?${qs({ q, context: opts.context, type: opts.type, limit: opts.limit ?? 50, scope: opts.context ? undefined : 'all' })}`,
  ).then((r) => r.results);

export const getMemory = (id: string) => api<Memory>(`/memory/memories/${id}`);
export const getRelated = (id: string) => api<{ related: Related[] }>(`/memory/memories/${id}/related`).then((r) => r.related);
/** Archived contexts are left out, as in every picker, unless asked for. */
export const listContexts = ({ includeArchived = false } = {}) => api<Context[]>(`/memory/contexts${includeArchived ? '?include_archived=true' : ''}`);
export const getContextCounts = ({ includeArchived = false } = {}) =>
  api<{ memories_by_context: StatusCount[] }>(`/memory/stats${includeArchived ? '?include_archived=true' : ''}`).then((r) => r.memories_by_context);
export const archiveContext = (slug: string) => api<Context>(`/memory/contexts/${slug}/archive`, { method: 'POST' });
export const unarchiveContext = (slug: string) => api<Context>(`/memory/contexts/${slug}/unarchive`, { method: 'POST' });

/** A compaction that can still be undone: `replaced` memories became `summaries`. */
export type Compaction = { id: string; created_at: string; created_by: string; summaries: number; replaced: number };
export type CompactedMemory = { id: string; title: string; content: string; status: string };
export type CompactionDetail = { id: string; summaries: (CompactedMemory & { replaces: CompactedMemory[] })[] };
/** The recent ones come with the first batch of memories to compact, of which one is enough here. */
export const listCompactions = (slug: string) =>
  api<{ compactions: Compaction[] | null }>(`/memory/contexts/${slug}/compaction?limit=1`).then((r) => r.compactions ?? []);
export const getCompaction = (slug: string, id: string) => api<CompactionDetail>(`/memory/contexts/${slug}/compaction/${id}`);
export const undoCompaction = (slug: string, id: string) => api<unknown>(`/memory/contexts/${slug}/compaction/${id}/undo`, { method: 'POST' });

export const CONTEXT_KINDS = ['project', 'domain', 'person', 'org'] as const;

export type NewMemory = { content: string; context: string; type: MemoryType; title?: string; importance?: number; occurred_at?: string } & Expiry;
export const createMemory = (m: NewMemory) => api<Memory>('/memory/memories', { method: 'POST', json: m });
/** Editing never rewrites in place: the API stores a new version and marks the old one superseded. */
export type MemoryPatch = { content?: string; title?: string; type?: MemoryType; importance?: number; occurred_at?: string | null } & Expiry;
export const updateMemory = (id: string, patch: MemoryPatch) => api<Memory>(`/memory/memories/${id}`, { method: 'PATCH', json: patch });
export const forgetMemory = (id: string) => api<unknown>(`/memory/memories/${id}`, { method: 'DELETE' });
export const createContext = (c: { slug: string; name: string; kind: string; description?: string } & Expiry) =>
  api<Context>('/memory/contexts', { method: 'POST', json: c });

export const updateContext = (slug: string, patch: { name?: string; kind?: string; description?: string } & Expiry) =>
  api<Context>(`/memory/contexts/${slug}`, { method: 'PATCH', json: patch });
export const deleteContext = (slug: string, force: boolean) =>
  api<{ slug: string; status: string; memories_deleted: number }>(`/memory/contexts/${slug}?force=${force}`, { method: 'DELETE' });
export const countContextMemories = (slug: string) =>
  listMemories({ context: slug, status: 'all', sort: 'created_at', order: 'desc', limit: 1, offset: 0 }).then((r) => r.total);

export const slugify = (s: string) =>
  s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 100);

/** Calendar days from `now` to the expiry, in local time; negative once it has passed. */
export function daysLeft(expiresAt: string, now = new Date()): number {
  const end = new Date(expiresAt);
  if (end.getTime() <= now.getTime()) return -1;
  const day = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  return Math.round((day(end) - day(now)) / 86_400_000);
}
