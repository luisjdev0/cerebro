// What the screens must not lose when their tab is left: unsaved form values and which form
// was open. Kept in memory only (never in storage) and dropped when the session ends.
import { dropEventDraft } from './eventDraft';

const drafts = new Map<string, unknown>();
const open = new Map<string, unknown>();
// Forms holding something that must not be kept (a password, a token's secret): only that there is
// something to lose, never the value.
const held = new Set<string>();

export const getDraft = <T>(key: string) => drafts.get(key) as T | undefined;
export const hasDraft = (key: string) => drafts.has(key) || held.has(key);
export const hasDrafts = () => drafts.size > 0 || held.size > 0;
export const dropDraft = (key: string) => {
  drafts.delete(key);
  held.delete(key);
};
export const holdUnsaved = (key: string, unsaved: boolean) => void (unsaved ? held.add(key) : held.delete(key));

/** Keeps the values of a flat form while they differ from the ones it started with. */
export function saveDraft<T extends object>(key: string, value: T, initial: T) {
  const changed = (Object.keys(value) as (keyof T)[]).some((k) => value[k] !== initial[k]);
  if (changed) drafts.set(key, value);
  else drafts.delete(key);
}

/** Brings a kept form up to date with a change made to its record from outside it. */
export function patchDraft(key: string, patch: object) {
  const kept = drafts.get(key);
  if (kept) drafts.set(key, { ...(kept as object), ...patch });
}

export const getOpen = <T>(screen: string) => (open.get(screen) as T | undefined) ?? null;
export const setOpen = (screen: string, value: unknown) => void (value === null ? open.delete(screen) : open.set(screen, value));

export function clearDrafts() {
  drafts.clear();
  open.clear();
  held.clear();
  dropEventDraft();
}
