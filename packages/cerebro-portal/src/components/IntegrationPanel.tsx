// The side panel of one integration: the address to register, the client id and its credential, and
// how to get them. A secret is written and never read back.
import { useState, type FormEvent } from 'react';
import { Download, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { copyText } from '../lib/clipboard';
import { useLocale } from '../lib/i18n';
import {
  activateCertificate,
  downloadCertificate,
  integrationBody,
  integrationForm,
  integrationProblem,
  newCertificate,
  removeIntegration,
  saveIntegration,
  withSecret,
  type Certificate,
  type CredentialType,
  type Integration,
  type IntegrationState,
} from '../lib/integrations';
import type { OAuthProvider } from '../lib/calendarSync';
import { useCalendarError } from './calendarParts';
import { DateField } from './DateField';
import { Confirm, Facts, useUnsaved } from './parts';
import { PanelFrame } from './SplitView';

/** The server's warning is in English: an expiry is said here in the person's language. */
export function useIntegrationWarning() {
  const { t } = useTranslation();
  const { formatDate } = useLocale();
  return (i: Integration): string | null => {
    if ((i.state !== 'expiring' && i.state !== 'expired') || !i.expires_on) return i.warning;
    const what = i.credential_type === 'certificate' ? 'certificate' : 'secret';
    return t(`integrations.warning.${what}.${i.state}`, { name: t(`integrations.names.${i.provider}`), date: formatDate(i.expires_on) });
  };
}

export const statePill = (state: IntegrationState, label: string) => (
  <span className="cb-pill cb-dotpill" data-integration={state}>{label}</span>
);

const STEPS = { google: ['project', 'client', 'address', 'publish'], microsoft: ['register', 'address', 'permissions', 'credential'] } as const;

function CertificateFacts({ certificate }: { certificate: Certificate }) {
  const { t } = useTranslation();
  const { formatDate } = useLocale();
  return (
    <Facts
      rows={[
        [t('integrations.fingerprint'), <code className="cb-break">{certificate.fingerprint}</code>],
        [t('integrations.certificateExpires'), certificate.expires_on ? formatDate(certificate.expires_on) : '—'],
      ]}
    />
  );
}

export function IntegrationPanel({ integration, ready, onClose, onChanged }: {
  integration: Integration;
  ready: boolean;
  onClose: () => void;
  onChanged: () => Promise<unknown>;
}) {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const warning = useIntegrationWarning()(integration);
  const provider = integration.provider as OAuthProvider;
  const microsoft = provider === 'microsoft';
  const name = t(`integrations.names.${provider}`);
  const [first] = useState(() => integrationForm(integration));
  const [form, setForm] = useState(first);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [copied, setCopied] = useState(false);
  const [asking, setAsking] = useState<'remove' | 'activate' | null>(null);
  const changed = JSON.stringify(form) !== JSON.stringify(first);
  // The secret is not kept in any draft: the guard only knows that something changed.
  useUnsaved(`integration:${provider}`, changed);
  const secret = form.credential === 'secret';
  const stored = integration.client_id !== null;

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      setAsking(null);
      await onChanged();
    } catch (e) {
      setAsking(null);
      setError(errMsg(e));
    }
    setBusy(false);
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (busy || integrationProblem(form, integration)) return;
    void run(async () => {
      await saveIntegration(provider, integrationBody(form, integration));
      setForm((f) => ({ ...f, secret: '' }));
    });
  };
  const copy = async () => setCopied(await copyText(integration.redirect_uri ?? ''));
  const download = (pending: boolean) => {
    setError(undefined);
    downloadCertificate(pending).catch((e) => setError(errMsg(e)));
  };

  return (
    <PanelFrame title={name} onClose={onClose}>
      {warning && <p role="alert" className="cb-warn">{warning}</p>}
      {integration.accounts_to_reconnect > 0 && <p className="cb-muted">{t('integrations.toReconnect', { count: integration.accounts_to_reconnect })}</p>}
      <div className="cb-field">
        <label htmlFor={`redirect-${provider}`}>{t('integrations.redirect')}</label>
        <div className="cb-row">
          <input id={`redirect-${provider}`} className="cb-input cb-mono cb-row__grow" readOnly value={integration.redirect_uri ?? ''} />
          <Button onClick={() => void copy()}>{copied ? t('integrations.copied') : t('integrations.copy')}</Button>
        </div>
        {integration.redirect_mode === 'paste' && <small>{t('integrations.pasteMode')}</small>}
      </div>

      <form className="cb-form" onSubmit={save}>
        <label className="cb-field">
          <span>{t('integrations.clientId')}</span>
          <input required maxLength={500} className="cb-input" autoComplete="off" spellCheck={false} value={form.clientId} onChange={(e) => setForm({ ...form, clientId: e.target.value })} />
        </label>
        {microsoft && (
          <>
            <label className="cb-field">
              <span>{t('integrations.tenant')}</span>
              <input maxLength={100} className="cb-input" autoComplete="off" spellCheck={false} placeholder="common" value={form.tenant} onChange={(e) => setForm({ ...form, tenant: e.target.value })} />
              <small>{t('integrations.tenantHint')}</small>
            </label>
            <div className="cb-field">
              <span>{t('integrations.credential')}</span>
              <div className="cb-seg cb-seg--fill" role="group" aria-label={t('integrations.credential')}>
                {(['certificate', 'secret'] as const).map((value: CredentialType) => (
                  <button key={value} type="button" aria-pressed={form.credential === value} onClick={() => setForm({ ...form, credential: value })}>
                    {t(`integrations.credentials.${value}`)}
                  </button>
                ))}
              </div>
            </div>
          </>
        )}
        {secret ? (
          <>
            <label className="cb-field">
              <span>{t('integrations.secret')}</span>
              <input
                type="password"
                maxLength={1000}
                className="cb-input"
                autoComplete="new-password"
                placeholder={integration.has_secret ? t('integrations.secretKept') : undefined}
                value={form.secret}
                onChange={(e) => setForm(withSecret(form, integration, e.target.value))}
              />
            </label>
            <DateField label={t('integrations.secretExpires')} value={form.expires} onChange={(expires) => setForm({ ...form, expires })} />
          </>
        ) : (
          !integration.certificate && <p className="cb-muted">{t('integrations.certificateOnSave')}</p>
        )}
        {error && <p role="alert" className="cb-error">{error}</p>}
        <div className="cb-buttons">
          <Button variant="primary" type="submit" disabled={busy || !ready || (stored && !changed) || integrationProblem(form, integration) !== null}>
            {busy ? t('calendar.saving') : t('calendar.save')}
          </Button>
          {stored && (
            <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setAsking('remove')}>
              <Trash2 size={14} aria-hidden /> {t('integrations.remove')}
            </button>
          )}
        </div>
      </form>

      {microsoft && !secret && integration.certificate && (
        <section className="cb-cert">
          <h3>{t('integrations.certificate')}</h3>
          <CertificateFacts certificate={integration.certificate} />
          <div className="cb-buttons">
            <Button onClick={() => download(false)}>
              <Download size={14} aria-hidden /> {t('integrations.download')}
            </Button>
            <Button disabled={busy || !ready} onClick={() => void run(newCertificate)}>{t('integrations.renew')}</Button>
          </div>
          {integration.pending_certificate && (
            <>
              <h3>{t('integrations.pending')}</h3>
              <p className="cb-muted">{t('integrations.pendingNote')}</p>
              <CertificateFacts certificate={integration.pending_certificate} />
              <div className="cb-buttons">
                <Button onClick={() => download(true)}>
                  <Download size={14} aria-hidden /> {t('integrations.downloadPending')}
                </Button>
                <Button variant="primary" disabled={busy} onClick={() => setAsking('activate')}>{t('integrations.activate')}</Button>
              </div>
            </>
          )}
        </section>
      )}

      <section className="cb-cert">
        <h3>{t('integrations.how')}</h3>
        <ol className="cb-steps">
          {STEPS[provider].map((step) => (
            <li key={step}>{t(`integrations.steps.${provider}.${step}`)}</li>
          ))}
        </ol>
        <a className="cb-open" href={integration.setup_docs} target="_blank" rel="noreferrer">{t('integrations.fullSteps')}</a>
      </section>

      <Confirm
        open={asking !== null}
        onOpenChange={(open) => !open && setAsking(null)}
        title={asking === 'activate' ? t('integrations.activateTitle') : t('integrations.removeTitle', { name })}
        description={asking === 'activate' ? t('integrations.activateDesc') : t('integrations.removeDesc', { count: integration.connected_accounts })}
        confirmLabel={asking === 'activate' ? t('integrations.activate') : t('integrations.remove')}
        cancelLabel={t('calendar.cancel')}
        isPending={busy}
        onConfirm={() => void run(asking === 'activate' ? activateCertificate : () => removeIntegration(provider))}
      />
    </PanelFrame>
  );
}
