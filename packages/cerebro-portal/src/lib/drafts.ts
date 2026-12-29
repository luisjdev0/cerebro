// What the Memory screens must not lose when their tab is left: unsaved form values and which form
// was open. Kept in memory only (never in storage) and dropped when the session ends.
const drafts = new Map<string, unknown>();
const open = new Map<string, unknown>();

export const getDraft = <T>(key: string) => drafts.get(key) as T | undefined;
export const hasDraft = (key: string) => drafts.has(key);
export const hasDrafts = () => drafts.size > 0;
export const dropDraft = (key: string) => void drafts.delete(key);

/** Keeps the values of a flat form while they differ from the ones it started with. */
export function saveDraft<T extends object>(key: string, value: T, initial: T) {
  const changed = (Object.keys(value) as (keyof T)[]).some((k) => value[k] !== initial[k]);
  if (changed) drafts.set(key, value);
  else drafts.delete(key);
}

export const getOpen = <T>(screen: string) => (open.get(screen) as T | undefined) ?? null;
export const setOpen = (screen: string, value: unknown) => void (value === null ? open.delete(screen) : open.set(screen, value));

export function clearDrafts() {
  drafts.clear();
  open.clear();
}
