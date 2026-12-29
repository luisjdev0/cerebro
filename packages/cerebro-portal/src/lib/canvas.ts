import { useSyncExternalStore } from 'react';

/** The size the sign-in screen is drawn at. */
export const CANVAS = { width: 1600, height: 900 };
// Below this the text gets too small to read; above it, needlessly large.
const MIN_SCALE = 0.8;
const MAX_SCALE = 2;

/** How much to scale the whole 1600x900 composition so it fits the window without changing its
 *  proportions, or `null` when the window is too small for that and the fluid layout applies. */
export function canvasScale(width: number, height: number): number | null {
  // Rounded down, so the scaled canvas never overflows by a fraction of a pixel.
  const fit = Math.floor(Math.min(width / CANVAS.width, height / CANVAS.height) * 1000) / 1000;
  return fit < MIN_SCALE ? null : Math.min(fit, MAX_SCALE);
}

const subscribe = (onChange: () => void) => {
  window.addEventListener('resize', onChange);
  return () => window.removeEventListener('resize', onChange);
};

export const useCanvasScale = (): number | null => useSyncExternalStore(subscribe, () => canvasScale(window.innerWidth, window.innerHeight));
