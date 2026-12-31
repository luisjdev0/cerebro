import { describe, expect, it } from 'vitest';
import { expiryPatch, newExpiry } from './expiry';

const at = '2027-01-07T00:00:00.000Z';

describe('expiry of a form', () => {
  it('sends nothing for a new permanent item', () => {
    expect(newExpiry('')).toEqual({});
  });

  it('sends days or the exact moment', () => {
    expect(newExpiry('7')).toEqual({ expires_in_days: 7 });
    expect(newExpiry(at)).toEqual({ expires_at: at });
  });

  it('leaves an untouched expiry alone when editing', () => {
    expect(expiryPatch(at, at)).toEqual({});
    expect(expiryPatch('', at)).toEqual({ expires_at: null });
    expect(expiryPatch('30', at)).toEqual({ expires_in_days: 30 });
  });
});
