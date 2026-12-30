import { describe, expect, it } from 'vitest';
import { timeLeft } from './account';

const now = Date.UTC(2026, 11, 30, 8, 0);
const at = (minutes: number) => new Date(now + minutes * 60_000).toISOString();

describe('timeLeft', () => {
  it('reads in minutes, hours or days', () => {
    expect(timeLeft(at(5), 'en', now)).toBe('5 minutes');
    expect(timeLeft(at(12 * 60 - 1), 'en', now)).toBe('12 hours');
    expect(timeLeft(at(12 * 60), 'es', now)).toBe('12 horas');
    expect(timeLeft(at(10 * 24 * 60), 'en', now)).toBe('10 days');
  });

  it('never goes to zero or backwards', () => {
    expect(timeLeft(at(-3), 'en', now)).toBe('1 minute');
  });
});
