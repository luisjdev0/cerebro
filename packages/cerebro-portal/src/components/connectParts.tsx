// The pieces of connecting an account: the trip to Google or Microsoft, and the CalDAV form.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { completeOAuth, startOAuth, type Connection, type OAuthProvider, type OAuthStart } from '../lib/calendarSync';
import { useCalendarError } from './calendarParts';

/**
 * `begin` asks for the provider's address. Where the provider can send the browser back, the page
 * leaves for it; otherwise it opens in another window and the landing address is pasted here.
 */
export function useOAuth(provider: OAuthProvider, { onLeave, onDone }: { onLeave: () => void; onDone: (c: Connection) => void }) {
  const errMsg = useCalendarError();
  const [started, setStarted] = useState<OAuthStart | null>(null);
  const [pasted, setPasted] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const begin = async () => {
    // Opened during the click, or the browser blocks it; closed again if it is not needed.
    const other = window.open('', '_blank');
    setBusy(true);
    setError(undefined);
    setStarted(null);
    setPasted('');
    try {
      const start = await startOAuth(provider);
      if (start.mode === 'auto') {
        other?.close();
        onLeave();
        window.location.assign(start.authorization_url);
        return;
      }
      if (other) {
        other.opener = null;
        other.location.replace(start.authorization_url);
      }
      setStarted(start);
    } catch (e) {
      other?.close();
      setError(errMsg(e));
    }
    setBusy(false);
  };
  const finish = async () => {
    if (!pasted.trim() || busy) return;
    setBusy(true);
    setError(undefined);
    try {
      onDone(await completeOAuth({ callback_url: pasted.trim() }));
      setStarted(null);
    } catch (e) {
      setError(errMsg(e));
    }
    setPasted('');
    setBusy(false);
  };
  const reset = () => {
    setStarted(null);
    setPasted('');
    setError(undefined);
  };
  return { started, pasted, setPasted, busy, error, begin, finish, reset };
}

export function PasteStep({ provider, flow }: { provider: string; flow: ReturnType<typeof useOAuth> }) {
  const { t } = useTranslation();
  if (!flow.started) return null;
  return (
    <section className="cb-paste">
      <ol>
        <li>
          {t('calendar.connections.paste.open', { provider })}{' '}
          <a className="cb-link" href={flow.started.authorization_url} target="_blank" rel="noopener noreferrer">
            {t('calendar.connections.paste.openAgain', { provider })}
          </a>
        </li>
        <li>{t('calendar.connections.paste.expected')}</li>
        <li>{t('calendar.connections.paste.copy')}</li>
      </ol>
      <label className="cb-field">
        <span>{t('calendar.connections.paste.field')}</span>
        <input className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="http://localhost:53682/cerebro/oauth?…" value={flow.pasted} onChange={(e) => flow.setPasted(e.target.value)} />
        <small>{t('calendar.connections.paste.time')}</small>
      </label>
      <div className="cb-buttons">
        <Button variant="primary" disabled={flow.busy || !flow.pasted.trim()} onClick={() => void flow.finish()}>
          {flow.busy ? t('calendar.connections.connecting') : t('calendar.connections.paste.finish')}
        </Button>
        {/* The sign-in works once: after a refusal only a new one does. */}
        {flow.error && <Button onClick={() => void flow.begin()}>{t('calendar.connections.paste.restart')}</Button>}
      </div>
    </section>
  );
}

export type DavForm = { server: string; username: string; password: string };
export const NO_DAV: DavForm = { server: '', username: '', password: '' };
export const davReady = (f: DavForm) => !!(f.server.trim() && f.username.trim() && f.password);
export const davBody = (f: DavForm) => ({ server_url: f.server.trim(), username: f.username.trim(), password: f.password });

export function DavFields({ form, autoFocus, set }: { form: DavForm; autoFocus?: boolean; set: (patch: Partial<DavForm>) => void }) {
  const { t } = useTranslation();
  return (
    <>
      <label className="cb-field">
        <span>{t('calendar.connections.dav.server')}</span>
        <input autoFocus={autoFocus} required maxLength={2000} className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="https://caldav.icloud.com" value={form.server} onChange={(e) => set({ server: e.target.value })} />
      </label>
      <label className="cb-field">
        <span>{t('calendar.connections.dav.username')}</span>
        <input required maxLength={500} className="cb-input" autoComplete="off" spellCheck={false} value={form.username} onChange={(e) => set({ username: e.target.value })} />
      </label>
      <label className="cb-field">
        <span>{t('calendar.connections.dav.password')}</span>
        <input type="password" required maxLength={1000} className="cb-input" autoComplete="new-password" value={form.password} onChange={(e) => set({ password: e.target.value })} />
        <small>{t('calendar.connections.dav.passwordHint')}</small>
      </label>
    </>
  );
}
