// The one new event being written: the calendar's side panel and the "New event" tab work on the same
// one, as the two forms of a new document do. Kept in memory only, and only for who began it.
import { useCallback, useSyncExternalStore } from 'react';
import type { EventForm } from './calendar';

type Draft = { owner: string; form: EventForm; place: 'panel' | 'tab' };

let draft: Draft | null = null;
const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
const store = (next: Draft | null) => {
  draft = next;
  listeners.forEach((listener) => listener());
};

/** For when the session ends. */
export const dropEventDraft = () => store(null);

export const readEventDraft = (owner: string) => (draft?.owner === owner ? draft : null);

export function useEventDraft(owner: string) {
  const current = useSyncExternalStore(subscribe, () => readEventDraft(owner));
  const set = useCallback((form: EventForm, place: Draft['place']) => store({ owner, form, place }), [owner]);
  const update = useCallback(
    (patch: Partial<EventForm>) => {
      const now = readEventDraft(owner);
      if (now) store({ ...now, form: { ...now.form, ...patch } });
    },
    [owner],
  );
  return { draft: current, set, update, clear: dropEventDraft };
}
