import { describe, expect, it } from 'vitest';
import { integrationBody, integrationForm, integrationProblem, withSecret, type Integration } from './integrations';

const saved = (over: Partial<Integration> = {}): Integration => ({
  provider: 'google', name: 'Google Calendar', setup_needed: true, configured: true, state: 'ready', client_id: 'id', tenant: null,
  credential_type: 'secret', has_secret: true, secret_expires_on: '2027-06-01', certificate: null, pending_certificate: null,
  expires_on: '2027-06-01', expires_in_days: 151, warning: null, connected_accounts: 1, accounts_to_reconnect: 0,
  redirect_uri: 'https://example.com/api/calendar/oauth/callback', redirect_mode: 'auto', setup_docs: '/docs/server/calendar-sync#google', ...over,
});

describe('integration form', () => {
  it('never holds a secret read from the server, and keeps it when none is typed', () => {
    const form = integrationForm(saved());
    expect(form.secret).toBe('');
    expect(integrationBody(form, saved())).toEqual({ client_id: 'id' });
  });

  it('forgets the date of the old secret when a new one is typed', () => {
    const form = withSecret(integrationForm(saved()), saved(), 'new');
    expect(form.expires).toBe('');
    expect(integrationBody(form, saved())).toEqual({ client_id: 'id', client_secret: 'new', secret_expires_on: null });
    expect(integrationBody({ ...form, expires: '2028-01-01' }, saved()).secret_expires_on).toBe('2028-01-01');
  });

  it('sends null to forget a date', () => {
    expect(integrationBody({ ...integrationForm(saved()), expires: '' }, saved())).toEqual({ client_id: 'id', secret_expires_on: null });
  });

  it('asks Microsoft for a certificate by default, and sends no secret with it', () => {
    const none = saved({ provider: 'microsoft', client_id: null, credential_type: null, has_secret: false, secret_expires_on: null });
    const form = { ...integrationForm(none), clientId: ' app ', secret: 'typed then changed my mind' };
    expect(form.credential).toBe('certificate');
    expect(integrationBody(form, none)).toEqual({ client_id: 'app', credential_type: 'certificate', tenant: 'common' });
  });

  it('requires a client id, and a secret when none is stored', () => {
    const none = saved({ client_id: null, has_secret: false, secret_expires_on: null });
    expect(integrationProblem(integrationForm(none), none)).toBe('client');
    expect(integrationProblem({ ...integrationForm(none), clientId: 'x' }, none)).toBe('secret');
    expect(integrationProblem(integrationForm(saved()), saved())).toBeNull();
  });
});
