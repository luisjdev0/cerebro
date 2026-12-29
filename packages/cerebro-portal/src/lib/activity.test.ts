import { describe, expect, it } from 'vitest';
import { totalsByDate } from './activity';

describe('totalsByDate', () => {
  it('sums created+updated across the selected modules only', () => {
    const a = {
      memory: [{ date: '2026-11-01', created: 2, updated: 1 }],
      docs: [{ date: '2026-11-01', created: 1, updated: 0 }],
      flows: [{ date: '2026-11-02', created: 0, updated: 4 }],
    };
    expect(totalsByDate(a, ['memory', 'docs']).get('2026-11-01')).toBe(4);
    expect(totalsByDate(a, ['flows']).get('2026-11-02')).toBe(4);
    expect(totalsByDate(a, ['memory']).has('2026-11-02')).toBe(false);
  });
});
