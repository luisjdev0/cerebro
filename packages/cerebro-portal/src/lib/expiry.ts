/** The value of the Expiry list: `''` permanent, a number of days, or an ISO 8601 moment. */
export type ExpiryValue = string;

export const EXPIRY_DAYS = [1, 7, 30] as const;
/** The furthest the API accepts. */
export const MAX_EXPIRY_DAYS = 3650;

/** What to send for `value`, given what the form started with: nothing when it did not change. */
export function expiryPatch(value: ExpiryValue, initial: ExpiryValue): { expires_at?: string | null; expires_in_days?: number } {
  if (value === initial) return {};
  if (value === '') return { expires_at: null };
  return /^\d+$/.test(value) ? { expires_in_days: Number(value) } : { expires_at: value };
}

/** A new item starts permanent, so only a chosen expiry is sent. */
export const newExpiry = (value: ExpiryValue) => expiryPatch(value, '') as { expires_at?: string; expires_in_days?: number };
