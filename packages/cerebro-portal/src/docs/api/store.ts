// The OpenAPI documents, read from this instance when the page needs them, and the token of "Try it".
import { useEffect, useMemo, useSyncExternalStore } from 'react';
import type { Lang } from '../../lib/preferences';
import { byResource, readEndpoints, SERVICE_IDS, type Endpoint, type ServiceId, type Spec, type Translation } from './model';

type Loaded = { status: 'loading' } | { status: 'ready'; spec: Spec } | { status: 'error'; reason: string };

type Translations = Partial<Record<ServiceId, Translation>>;

let specs: Partial<Record<ServiceId, Loaded>> = {};
let spanish: Translations | null = null;
let token = '';
let version = 0;
const listeners = new Set<() => void>();
const changed = () => {
  version++;
  listeners.forEach((listener) => listener());
};
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export async function loadSpec(id: ServiceId): Promise<void> {
  const known = specs[id]?.status;
  if (known === 'loading' || known === 'ready') return;
  specs = { ...specs, [id]: { status: 'loading' } };
  changed();
  let next: Loaded;
  try {
    const response = await fetch(`/api/${id}/openapi.json`, { signal: AbortSignal.timeout(15_000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const spec = (await response.json()) as Spec;
    if (!spec?.paths) throw new Error('not an OpenAPI document');
    next = { status: 'ready', spec };
  } catch (error) {
    next = { status: 'error', reason: error instanceof Error ? error.message : String(error) };
  }
  specs = { ...specs, [id]: next };
  changed();
}

async function loadSpanish() {
  if (spanish) return;
  spanish = (await import('../../../content/docs/es/api-reference.json')).default as Translations;
  changed();
}

export type ServiceState = {
  id: ServiceId;
  status: Loaded['status'];
  reason?: string;
  endpoints: Endpoint[];
};

/** The four services in the reader's language. */
export function useApi(lang: Lang): { services: ServiceState[]; byId: Map<string, Endpoint> } {
  const current = useSyncExternalStore(subscribe, () => version);
  useEffect(() => {
    SERVICE_IDS.forEach((id) => void loadSpec(id));
  }, []);
  useEffect(() => {
    if (lang === 'es') void loadSpanish().catch(() => undefined); // English stays
  }, [lang]);
  return useMemo(() => {
    const services = SERVICE_IDS.map((id): ServiceState => {
      const loaded = specs[id] ?? { status: 'loading' };
      return {
        id,
        status: loaded.status,
        ...(loaded.status === 'error' ? { reason: loaded.reason } : {}),
        endpoints: loaded.status === 'ready' ? byResource(readEndpoints(id, loaded.spec, lang === 'es' ? spanish?.[id] : undefined)) : [],
      };
    });
    return { services, byId: new Map(services.flatMap((s) => s.endpoints.map((e) => [e.id, e] as const))) };
  }, [lang, current]);
}

/** Kept in memory only: never in storage, the address or a history entry. A reload forgets it. */
export const setToken = (value: string) => {
  token = value;
  changed();
};
export const useToken = () => useSyncExternalStore(subscribe, () => token);
