// What an administrator sets up for Google and Microsoft. Secrets are written, never read back.
import { api, ApiError, apiUrl, loadSession } from './api';
import type { OAuthProvider } from './calendarSync';

const BASE = '/calendar/integrations';

export const INTEGRATIONS_PATH = '/admin/integrations';

export type IntegrationState = 'not_configured' | 'incomplete' | 'ready' | 'expiring' | 'expired' | 'unavailable';
export type CredentialType = 'secret' | 'certificate';
export type Certificate = { fingerprint: string; expires_on: string | null };

export type Integration = {
  provider: OAuthProvider | 'caldav';
  name: string;
  setup_needed: boolean;
  configured: boolean;
  state: IntegrationState;
  client_id: string | null;
  tenant: string | null;
  credential_type: CredentialType | null;
  has_secret: boolean;
  secret_expires_on: string | null;
  certificate: Certificate | null;
  pending_certificate: Certificate | null;
  expires_on: string | null;
  expires_in_days: number | null;
  warning: string | null;
  connected_accounts: number;
  accounts_to_reconnect: number;
  redirect_uri: string | null;
  redirect_mode: 'auto' | 'paste' | null;
  setup_docs: string;
};

export const listIntegrations = () => api<{ items: Integration[]; encryption_ready: boolean }>(BASE);
export const saveIntegration = (provider: OAuthProvider, body: Record<string, unknown>) =>
  api<Integration>(`${BASE}/${provider}`, { method: 'PUT', json: body });
export const removeIntegration = (provider: OAuthProvider) => api<unknown>(`${BASE}/${provider}`, { method: 'DELETE' });
export const newCertificate = () => api<Integration>(`${BASE}/microsoft/certificate`, { method: 'POST' });
export const activateCertificate = () => api<Integration>(`${BASE}/microsoft/certificate/activate`, { method: 'POST' });

/** The public certificate as a file; the request needs the token, so a plain link would not do. */
export async function downloadCertificate(pending: boolean): Promise<void> {
  const session = loadSession();
  let res: Response;
  try {
    res = await fetch(apiUrl(`${BASE}/microsoft/certificate?pending=${pending}`), { headers: session ? { Authorization: `Bearer ${session.token}` } : {} });
  } catch {
    throw new ApiError(0, 'Could not reach the server');
  }
  if (!res.ok) throw new ApiError(res.status, `HTTP ${res.status}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = 'cerebro-calendar.crt';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export type IntegrationForm = { clientId: string; secret: string; expires: string; tenant: string; credential: CredentialType };

export const integrationForm = (saved: Integration): IntegrationForm => ({
  clientId: saved.client_id ?? '',
  secret: '',
  expires: saved.secret_expires_on ?? '',
  tenant: saved.tenant ?? '',
  credential: saved.credential_type ?? (saved.provider === 'microsoft' ? 'certificate' : 'secret'),
});

/** The date of the old secret says nothing about a new one: writing a secret empties an untouched date. */
export function withSecret(form: IntegrationForm, saved: Integration, secret: string): IntegrationForm {
  const untouched = form.expires === (saved.secret_expires_on ?? '');
  return { ...form, secret, expires: !form.secret && secret && untouched ? '' : form.expires };
}

export function integrationProblem(form: IntegrationForm, saved: Integration): 'client' | 'secret' | null {
  if (!form.clientId.trim()) return 'client';
  if (form.credential === 'secret' && !form.secret && !saved.has_secret) return 'secret';
  return null;
}

/** An omitted secret is kept; a null date forgets the stored one. */
export function integrationBody(form: IntegrationForm, saved: Integration): Record<string, unknown> {
  const body: Record<string, unknown> = { client_id: form.clientId.trim() };
  const usesSecret = form.credential === 'secret';
  if (usesSecret && form.secret) body.client_secret = form.secret;
  if (usesSecret && (form.secret || form.expires !== (saved.secret_expires_on ?? ''))) body.secret_expires_on = form.expires || null;
  if (saved.provider === 'microsoft') {
    body.credential_type = form.credential;
    body.tenant = form.tenant.trim() || 'common';
  }
  return body;
}
