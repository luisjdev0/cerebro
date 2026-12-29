import { describe, expect, it } from 'vitest';
import { activeHeading, headingIds, headingSlug, startsWithTitle, tocEntries, type Heading } from './outline';

const h = (level: number, text: string): Heading => ({ level, text, id: headingSlug(text) });

describe('anchors', () => {
  it('slugs headings like GitHub, keeping letters of any language', () => {
    expect(headingSlug('  Texto y énfasis ')).toBe('texto-y-énfasis');
    expect(headingSlug('1. What’s new?')).toBe('1-whats-new');
  });
  it('keeps every id unique', () => {
    expect(headingIds(['A', 'A', 'a-1', 'A'])).toEqual(['a', 'a-1', 'a-1-1', 'a-2']);
    expect(headingIds(['!!', '??'])).toEqual(['section', 'section-1']);
  });
});

describe('table of contents', () => {
  it('leaves out the title and keeps three levels', () => {
    const toc = tocEntries([h(1, 'Title'), h(2, 'One'), h(3, 'Sub'), h(4, 'Detail'), h(5, 'Fine'), h(2, 'Two')]);
    expect(toc.map((x) => x.text)).toEqual(['One', 'Sub', 'Detail', 'Two']);
  });
  it('keeps top headings when there are several, and skips empty ones', () => {
    expect(tocEntries([h(1, 'Part one'), h(2, ''), h(1, 'Part two')]).map((x) => x.text)).toEqual(['Part one', 'Part two']);
    expect(tocEntries([h(1, 'Only a title')])).toEqual([]);
    expect(tocEntries([])).toEqual([]);
  });
});

describe('current section', () => {
  it('is the last heading past the reading line, the first before any, the last at the end', () => {
    expect(activeHeading([40, 300], false)).toBe(0);
    expect(activeHeading([-500, 0, 300], false)).toBe(1);
    expect(activeHeading([-500, 100, 300], true)).toBe(2);
    expect(activeHeading([], true)).toBe(-1);
  });
});

describe('title', () => {
  it('knows when the markdown brings its own', () => {
    expect(startsWithTitle('\n# Hello\ntext')).toBe(true);
    expect(startsWithTitle('Hello\n===\ntext')).toBe(true);
    expect(startsWithTitle('## Section')).toBe(false);
    expect(startsWithTitle('Just text\n\n# Later')).toBe(false);
  });
});
