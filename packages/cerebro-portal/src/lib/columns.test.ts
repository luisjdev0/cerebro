import { describe, expect, it } from 'vitest';
import { DEFAULT_LAYOUT, isCustomised, ownOrder, parseColumns } from './columns';

describe('column layout', () => {
  it('survives missing and corrupt values', () => {
    for (const raw of [null, '', '{', '3', 'null', '"x"', '[]']) expect(parseColumns(raw)).toEqual(DEFAULT_LAYOUT);
  });
  it('keeps only what is well formed', () => {
    const raw = JSON.stringify({ order: ['b', 4, 'a'], widths: { a: 120, b: -1, c: 'wide' } });
    expect(parseColumns(raw)).toEqual({ order: ['b', 'a'], widths: { a: 120 } });
    expect(parseColumns('{"order":"a","widths":[1]}')).toEqual(DEFAULT_LAYOUT);
  });
  it('knows when something was customised', () => {
    expect(isCustomised(DEFAULT_LAYOUT)).toBe(false);
    expect(isCustomised({ order: ['b'], widths: {} })).toBe(true);
    expect(isCustomised({ order: [], widths: { a: 90 } })).toBe(true);
    expect(ownOrder(['a', 'b'], ['a', 'b'])).toEqual([]);
    expect(ownOrder(['b', 'a'], ['a', 'b'])).toEqual(['b', 'a']);
  });
});
