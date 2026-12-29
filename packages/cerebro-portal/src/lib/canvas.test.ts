import { describe, expect, it } from 'vitest';
import { canvasScale } from './canvas';

describe('sign-in canvas scale', () => {
  it('fits the tighter side, within limits', () => {
    expect(canvasScale(1600, 900)).toBe(1);
    expect(canvasScale(2560, 1440)).toBe(1.6);
    expect(canvasScale(1920, 930)).toBe(1.033);
    expect(canvasScale(1366, 768)).toBe(0.853);
    expect(canvasScale(5120, 2880)).toBe(2);
  });

  it('leaves small windows to the fluid layout', () => {
    expect(canvasScale(390, 844)).toBeNull();
    expect(canvasScale(1024, 700)).toBeNull();
    expect(canvasScale(1366, 650)).toBeNull();
  });
});
