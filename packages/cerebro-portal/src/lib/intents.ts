// What the search asks a screen to do ("New user"). The screen may not be on view yet: the request
// waits until the screen takes it.
import { useEffect, useRef } from 'react';
import type { PanelId } from './shell';

/** A screen's action, or a part of a screen to go to. */
export type Intent = PanelId | 'sessions' | 'importDocCategory' | 'importFlowCategory';

const pending = new Set<Intent>();
const listeners = new Set<() => void>();

export function requestIntent(panel: Intent): void {
  pending.add(panel);
  listeners.forEach((notify) => notify());
}

/** True once per request. */
export function takeIntent(panel: Intent): boolean {
  return pending.delete(panel);
}

/** Runs `act` when the search asks for this screen's action, on mount or while it is on view. */
export function useIntent(panel: Intent, act: () => void): void {
  const latest = useRef(act);
  latest.current = act;
  useEffect(() => {
    const check = () => {
      if (takeIntent(panel)) latest.current();
    };
    check();
    listeners.add(check);
    return () => void listeners.delete(check);
  }, [panel]);
}
