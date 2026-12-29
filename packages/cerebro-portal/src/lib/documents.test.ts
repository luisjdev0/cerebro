import { describe, expect, it } from 'vitest';
import { bodyExcerpt, docUrl, parseDocParam, plainExcerpt } from './documents';

describe('plainExcerpt', () => {
  it('strips markdown noise into one line', () => {
    expect(plainExcerpt('# Title\n\nSome **bold** text and a [link](http://x.y).\n\n- item')).toBe('Title Some bold text and a link. item');
  });
  it('drops fenced code blocks', () => {
    expect(plainExcerpt('before\n```js\nconst a = 1;\n```\nafter')).toBe('before after');
  });
});

describe('document addresses', () => {
  it('reads category/slug and writes it back', () => {
    expect(parseDocParam('notes/a-b')).toEqual({ category: 'notes', slug: 'a-b' });
    for (const bad of [null, '', 'notes', '/x', 'notes/']) expect(parseDocParam(bad)).toBeNull();
    expect(docUrl('notes', 'a-b')).toBe('/documents?doc=notes/a-b');
  });
});

describe('bodyExcerpt', () => {
  it('does not repeat the title', () => {
    expect(bodyExcerpt({ title: 'A_B notes', excerpt: '# A_B notes\nThe body' })).toBe('The body');
    expect(bodyExcerpt({ title: 'Other', excerpt: 'The body' })).toBe('The body');
  });
});
