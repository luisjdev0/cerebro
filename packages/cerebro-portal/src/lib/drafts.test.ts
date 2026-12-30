import { beforeEach, describe, expect, it } from 'vitest';
import { clearDrafts, dropDraft, getDraft, getOpen, hasDraft, hasDrafts, holdUnsaved, saveDraft, setOpen } from './drafts';

beforeEach(clearDrafts);

describe('drafts', () => {
  const initial = { name: 'a', size: 1 };
  it('keeps a form only while it differs from where it started', () => {
    saveDraft('x', { name: 'b', size: 1 }, initial);
    expect(getDraft('x')).toEqual({ name: 'b', size: 1 });
    expect(hasDrafts()).toBe(true);
    saveDraft('x', { ...initial }, initial);
    expect(hasDraft('x')).toBe(false);
    expect(hasDrafts()).toBe(false);
  });
  it('forgets everything when the session ends, open panels included', () => {
    saveDraft('x', { name: 'b', size: 1 }, initial);
    setOpen('records', 'new');
    expect(getOpen('records')).toBe('new');
    clearDrafts();
    expect(hasDrafts()).toBe(false);
    expect(getOpen('records')).toBeNull();
  });
  it('knows there is something to lose without keeping it', () => {
    holdUnsaved('p', true);
    expect(hasDraft('p')).toBe(true);
    expect(getDraft('p')).toBeUndefined();
    dropDraft('p');
    expect(hasDrafts()).toBe(false);
  });
});
