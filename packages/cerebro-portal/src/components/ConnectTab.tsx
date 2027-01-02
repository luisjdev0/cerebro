// Connecting a calendar, in a tab of its own: an account at a provider, or an .ics link. Once an account
// is connected the tab is about it (`ref` is its id): which of its calendars to bring.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Button, usePhone } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { CONNECTIONS_PATH, importCalendar, REFRESH_CHOICES, type SyncMode } from '../lib/calendar';
import {
  addMode,
  addRemoteCalendar,
  connectCalDav,
  listConnections,
  listProviders,
  ADD_WITH,
  loadAddWith,
  remoteCalendars,
  saveAddWith,
  type AddWith,
  type Connection,
  type OAuthProvider,
  type ProviderInfo,
  type RemoteCalendar,
} from '../lib/calendarSync';
import { docDraftKey, useDocTabs } from '../lib/docTabs';
import { INTEGRATIONS_PATH } from '../lib/integrations';
import { Dot, Pick, Swatches, useCalendarError } from './calendarParts';
import { davBody, DavFields, davReady, NO_DAV, PasteStep, useOAuth } from './connectParts';
import { Credits } from './Credits';
import { Skeleton } from './listParts';
import { useUnsaved } from './parts';
import { useSidePanel } from './SplitView';

const CARDS = ['google', 'microsoft', 'caldav', 'ics'] as const;
type Card = (typeof CARDS)[number];

export function useRefreshText() {
  const { t } = useTranslation();
  return (minutes: number) =>
    minutes % 60 === 0 ? t('calendar.connections.everyHours', { count: minutes / 60 }) : t('calendar.connections.everyMinutes', { count: minutes });
}

/** The tab: a bar with what can be done, the content in the middle and the settings at the side. */
function Frame({ actions, side, children, onSubmit }: { actions: ReactNode; side: ReactNode; children: ReactNode; onSubmit?: () => void }) {
  const { t } = useTranslation();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const { overlay, width, resizer } = useSidePanel(root);
  const title = t('calendar.connections.connect');
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit?.();
  };
  return (
    <div ref={setRoot} className="cb-split cb-reader" data-overlay={overlay || undefined}>
      <form className="cb-reader__body" onSubmit={submit}>
        <article className="cb-reader__main" aria-label={title}>
          <div className="cb-readbar" data-editing>
            <span className="cb-muted">{title}</span>
            <div className="cb-readbar__end">{actions}</div>
          </div>
          <div className="cb-column cb-form">{children}</div>
          <Credits className="cb-credits" />
        </article>
        <aside className="cb-docside" aria-label={t('calendar.form.settings')} style={overlay ? undefined : { width }}>
          {resizer}
          <div className="cb-docside__scroll">{side}</div>
        </aside>
      </form>
    </div>
  );
}

function ModeSection({ mode, fixed, note, onChange, children }: { mode: SyncMode; fixed?: boolean; note?: string; onChange: (mode: SyncMode) => void; children?: ReactNode }) {
  const { t } = useTranslation();
  return (
    <section>
      <h3>{t('calendar.connections.sync')}</h3>
      <div className="cb-seg cb-seg--fill" role="group" aria-label={t('calendar.connections.sync')}>
        {(['two_way', 'read_only'] as const).map((value) => (
          <button key={value} type="button" aria-pressed={mode === value} disabled={fixed} onClick={() => onChange(value)}>
            {t(`calendar.connections.mode.${value}`)}
          </button>
        ))}
      </div>
      <p className="cb-muted">{t(`calendar.connections.modeNote.${mode}`)}</p>
      {note && <p className="cb-muted">{note}</p>}
      {children}
    </section>
  );
}

function ColorSection({ color, onChange }: { color: string; onChange: (color: string) => void }) {
  const { t } = useTranslation();
  return (
    <section>
      <h3>{t('calendar.color')}</h3>
      <Swatches label={t('calendar.color')} value={color} onChange={onChange} />
    </section>
  );
}

function NewConnection({ docKey }: { docKey: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const errMsg = useCalendarError();
  const refreshText = useRefreshText();
  const phone = usePhone();
  const { isAdmin } = useAuth();
  const { close, update } = useDocTabs();
  const [providers, setProviders] = useState<ProviderInfo[] | null>(null);
  /** The master user and limited tokens cannot hold accounts. */
  const [noAccounts, setNoAccounts] = useState(false);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState<Card>();
  // Nothing is remembered until the form is sent: a cancelled one leaves no trace.
  const [addWith, setAddWith] = useState<AddWith>(ADD_WITH);
  const [link, setLink] = useState({ name: '', url: '', refresh: 60 });
  const [dav, setDav] = useState(NO_DAV);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const load = () => {
    setFailed(false);
    const holds = listConnections().then(
      () => false,
      (e) => e instanceof ApiError && e.status === 403,
    );
    Promise.all([listProviders(), holds]).then(
      ([list, refused]) => {
        setProviders(list);
        setNoAccounts(refused);
      },
      () => setFailed(true),
    );
  };
  useEffect(load, []);

  const available = (card: Card) => card === 'ics' || (!noAccounts && !!providers?.find((p) => p.provider === card)?.available);
  const card: Card = picked ?? CARDS.find(available) ?? 'ics';
  const oauthProvider: OAuthProvider = card === 'microsoft' ? 'microsoft' : 'google';
  const providerName = t(`calendar.provider.${card}`);
  const set = (patch: Partial<AddWith>) => {
    const next = { ...addWith, ...patch };
    setAddWith(next);
    // While the pasted code is awaited the form is already sent.
    if (oauth.started) saveAddWith(next);
  };

  // Where the account is connected, the tab goes on to choosing its calendars.
  const connected = (connection: Connection) => {
    update(docKey, { ref: connection.id });
  };
  const oauth = useOAuth(oauthProvider, { onLeave: () => close(docKey), onDone: connected });

  // The password is not kept in any draft: the guard only knows that something is typed.
  useUnsaved(docDraftKey(docKey), !!(link.name || link.url || dav.server || dav.username || dav.password || oauth.pasted));

  const leave = (to: string) => {
    close(docKey);
    navigate(to);
  };
  const choose = (next: Card) => {
    setPicked(next);
    setError(undefined);
    oauth.reset();
  };

  const ready =
    card === 'ics' ? !!link.name.trim() && /^(https?|webcal):\/\/\S+$/i.test(link.url.trim()) : card === 'caldav' ? davReady(dav) : !oauth.started;
  const working = busy || oauth.busy;

  const submit = async () => {
    if (!providers || !ready || working || !available(card)) return;
    // The step that chooses the calendars starts from these.
    if (card !== 'ics') saveAddWith(addWith);
    if (card === 'google' || card === 'microsoft') return void oauth.begin();
    setBusy(true);
    setError(undefined);
    try {
      if (card === 'ics') {
        const created = await importCalendar({ name: link.name.trim(), url: link.url.trim(), color: addWith.color, refresh_minutes: link.refresh });
        return leave(`${CONNECTIONS_PATH}?open=${created.id}`);
      }
      const connection = await connectCalDav(davBody(dav));
      setDav(NO_DAV);
      connected(connection);
    } catch (e) {
      setError(errMsg(e));
    }
    setBusy(false);
  };

  const action =
    card === 'google' || card === 'microsoft'
      ? t('calendar.connections.continueWith', { provider: providerName })
      : t('calendar.connections.submit');

  return (
    <Frame
      onSubmit={() => void submit()}
      actions={
        <>
          <Button disabled={working} onClick={() => leave(CONNECTIONS_PATH)}>{t('calendar.cancel')}</Button>
          {!oauth.started && (
            <Button variant="primary" type="submit" disabled={!providers || working || !ready || !available(card)}>
              {working ? t('calendar.connections.connecting') : action}
            </Button>
          )}
        </>
      }
      side={
        <>
          <ModeSection
            mode={card === 'ics' ? 'read_only' : addWith.mode}
            fixed={card === 'ics'}
            note={card === 'ics' ? undefined : t('calendar.connections.addWithNote')}
            onChange={(mode) => set({ mode })}
          >
            {card === 'ics' && (
              <Pick label={t('calendar.connections.interval')} value={link.refresh} options={REFRESH_CHOICES.map((m) => [m, refreshText(m)])} onChange={(v) => setLink((f) => ({ ...f, refresh: Number(v) }))} />
            )}
          </ModeSection>
          <ColorSection color={addWith.color} onChange={(color) => set({ color })} />
        </>
      }
    >
      {(error ?? oauth.error) && <p role="alert" className="cb-error">{error ?? oauth.error}</p>}
      {failed && (
        <p role="alert" className="cb-error">
          {t('calendar.connections.providersError')} <button type="button" className="cb-link" onClick={load}>{t('calendar.retry')}</button>
        </p>
      )}
      <div className="cb-field">
        <span>{t('calendar.connections.from')}</span>
        <div className="cb-providers">
          {CARDS.map((p) => {
            const ready = !providers ? p === 'ics' : available(p);
            // An administrator can fix it: their card leads to where.
            const fix = !!providers && !ready && !noAccounts && isAdmin;
            return (
              <button key={p} type="button" aria-pressed={p === card} disabled={!ready && !fix} onClick={() => (fix ? leave(`${INTEGRATIONS_PATH}?open=${p}`) : choose(p))}>
                <b>{t(`calendar.connections.providers.${p}.name`)}</b>
                <small>
                  {!providers || ready
                    ? t(`calendar.connections.providers.${p}.hint`)
                    : t(noAccounts ? 'calendar.connections.needsAccount' : fix ? 'calendar.connections.needsSetupAdmin' : 'calendar.connections.needsSetup')}
                </small>
              </button>
            );
          })}
        </div>
      </div>
      {noAccounts && <p className="cb-note">{t('calendar.connections.noAccount')}</p>}

      {(card === 'google' || card === 'microsoft') && providers && (
        <>
          {!oauth.started && <p className="cb-muted">{t('calendar.connections.continueNote', { provider: providerName })}</p>}
          <PasteStep provider={providerName} flow={oauth} />
        </>
      )}
      {card === 'caldav' && (
        <>
          <DavFields form={dav} autoFocus={!phone} set={(patch) => setDav((f) => ({ ...f, ...patch }))} />
          <p className="cb-muted">{t('calendar.connections.thenChoose')}</p>
        </>
      )}
      {card === 'ics' && (
        <>
          <label className="cb-field">
            <span>{t('calendar.connections.name')}</span>
            <input autoFocus={!phone} required maxLength={100} className="cb-input" value={link.name} onChange={(e) => setLink((f) => ({ ...f, name: e.target.value }))} />
          </label>
          <label className="cb-field">
            <span>{t('calendar.connections.url')}</span>
            <input required maxLength={2000} className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="https://…/basic.ics" value={link.url} onChange={(e) => setLink((f) => ({ ...f, url: e.target.value }))} />
            <small>{t('calendar.connections.urlHint')}</small>
          </label>
        </>
      )}
    </Frame>
  );
}

/** Signing in again to an account the provider no longer accepts. */
function Reconnect({ connection, onDone, onLeave }: { connection: Connection; onDone: () => void; onLeave: () => void }) {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const dav0 = { server: connection.server_host ? `https://${connection.server_host}` : '', username: connection.account, password: '' };
  const [dav, setDav] = useState(dav0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const caldav = connection.provider === 'caldav';
  const oauth = useOAuth(connection.provider === 'microsoft' ? 'microsoft' : 'google', { onLeave, onDone });
  const provider = t(`calendar.provider.${connection.provider}`);
  useUnsaved(`connection:${connection.id}`, !!(dav.password || oauth.pasted));

  const again = async () => {
    setBusy(true);
    setError(undefined);
    try {
      await connectCalDav(davBody(dav));
      onDone();
    } catch (e) {
      setError(errMsg(e));
      setBusy(false);
    }
  };

  return (
    <div className="cb-reconnect">
      <p className="cb-warn">{t('calendar.connections.reauth', { account: connection.account })}</p>
      {(error ?? oauth.error) && <p role="alert" className="cb-error">{error ?? oauth.error}</p>}
      {caldav && <DavFields form={dav} set={(patch) => setDav((f) => ({ ...f, ...patch }))} />}
      {!oauth.started && (
        <div className="cb-buttons">
          <Button variant="primary" disabled={busy || oauth.busy || (caldav && !davReady(dav))} onClick={() => void (caldav ? again() : oauth.begin())}>
            {busy || oauth.busy ? t('calendar.connections.connecting') : t('calendar.connections.connectAgain')}
          </Button>
        </div>
      )}
      <PasteStep provider={provider} flow={oauth} />
    </div>
  );
}

function ChooseCalendars({ docKey, id }: { docKey: string; id: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const errMsg = useCalendarError();
  const { close, update } = useDocTabs();
  const [connection, setConnection] = useState<Connection | null>(null);
  const [calendars, setCalendars] = useState<RemoteCalendar[] | null>(null);
  const [addWith, setAddWith] = useState<AddWith>(loadAddWith);
  /** The rows whose direction was chosen apart from the one at the side. */
  const [modes, setModes] = useState<Record<string, SyncMode>>({});
  const [adding, setAdding] = useState<string>();
  const [error, setError] = useState<string>();

  const load = async () => {
    setError(undefined);
    try {
      const found = (await listConnections()).find((c) => c.id === id);
      if (!found) return setError(t('calendar.errors.missing'));
      setConnection(found);
      if (found.status === 'ok') setCalendars(await remoteCalendars(id));
    } catch (e) {
      setError(errMsg(e));
      // Asking for the calendars is how a refused sign-in is found out.
      if (e instanceof ApiError && e.status === 409) {
        const found = await listConnections().then((list) => list.find((c) => c.id === id), () => undefined);
        if (found) setConnection(found);
      }
    }
  };
  useEffect(() => void load(), [id]); // eslint-disable-line react-hooks/exhaustive-deps
  // One tab per account, named after it.
  useEffect(() => {
    if (connection) update(docKey, { title: connection.account });
  }, [connection?.account]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (patch: Partial<AddWith>) => {
    const next = { ...addWith, ...patch };
    setAddWith(next);
    saveAddWith(next);
    if (patch.mode) setModes({});
  };
  const add = async (calendar: RemoteCalendar) => {
    setAdding(calendar.remote_id);
    setError(undefined);
    try {
      const created = await addRemoteCalendar(id, { remote_id: calendar.remote_id, sync_mode: addMode(calendar, modes[calendar.remote_id] ?? addWith.mode), color: addWith.color });
      setCalendars((list) => list!.map((c) => (c.remote_id === calendar.remote_id ? { ...c, calendar_id: created.id } : c)));
    } catch (e) {
      setError(errMsg(e));
    }
    setAdding(undefined);
  };
  const done = () => {
    close(docKey);
    navigate(CONNECTIONS_PATH);
  };
  const reauth = connection?.status === 'reauth';

  return (
    <Frame
      actions={<Button variant="primary" onClick={done}>{t('calendar.connections.done')}</Button>}
      side={
        <>
          <ModeSection mode={addWith.mode} note={t('calendar.connections.addWithNote')} onChange={(mode) => set({ mode })} />
          <ColorSection color={addWith.color} onChange={(color) => set({ color })} />
        </>
      }
    >
      {error && (
        <p role="alert" className="cb-error">
          {error} {!reauth && <button type="button" className="cb-link" onClick={() => void load()}>{t('calendar.retry')}</button>}
        </p>
      )}
      {connection && (
        <p className="cb-detail__text">
          <b>{connection.account}</b> <span className="cb-muted">· {t(`calendar.provider.${connection.provider}`)}</span>
        </p>
      )}
      {reauth && (
        <Reconnect
          connection={connection}
          onLeave={() => close(docKey)}
          onDone={() => {
            setConnection({ ...connection, status: 'ok' });
            void load();
          }}
        />
      )}
      {!reauth && calendars === null && !error && <Skeleton rows={4} />}
      {!reauth && calendars && (
        <div className="cb-field">
          <span>{t('calendar.connections.choose')}</span>
          {calendars.length === 0 && <p className="cb-muted">{t('calendar.connections.noCalendars')}</p>}
          <ul className="cb-remote">
            {calendars.map((calendar) => (
              <li key={calendar.remote_id}>
                <span className="cb-remote__name">
                  <Dot color={calendar.color ?? addWith.color} />
                  <span>
                    {calendar.name}
                    {!calendar.writable && <small>{t('calendar.connections.notWritable')}</small>}
                  </span>
                </span>
                {calendar.calendar_id ? (
                  <Link className="cb-open" to={`${CONNECTIONS_PATH}?open=${calendar.calendar_id}`}>{t('calendar.connections.added')}</Link>
                ) : (
                  <>
                    <Pick
                      label={t('calendar.connections.syncOf', { name: calendar.name })}
                      hideLabel
                      disabled={!calendar.writable}
                      value={addMode(calendar, modes[calendar.remote_id] ?? addWith.mode)}
                      options={(['two_way', 'read_only'] as const).map((m) => [m, t(`calendar.connections.mode.${m}`)])}
                      onChange={(value) => setModes((m) => ({ ...m, [calendar.remote_id]: value as SyncMode }))}
                    />
                    <Button disabled={!!adding} aria-label={t('calendar.connections.addNamed', { name: calendar.name })} onClick={() => void add(calendar)}>
                      {adding === calendar.remote_id ? t('calendar.connections.adding') : t('calendar.connections.add')}
                    </Button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Frame>
  );
}

export function ConnectTab({ docKey }: { docKey: string }) {
  const { t } = useTranslation();
  const { docs, update } = useDocTabs();
  const ref = docs[docKey]?.ref;
  const title = t('calendar.connections.connect');
  // The tab is named in the language on view.
  useEffect(() => {
    if (ref === 'new') update(docKey, { title });
  }, [title, ref]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ref) return null;
  return ref === 'new' ? <NewConnection docKey={docKey} /> : <ChooseCalendars key={ref} docKey={docKey} id={ref} />;
}
