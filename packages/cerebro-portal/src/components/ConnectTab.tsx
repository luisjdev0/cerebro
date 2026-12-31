// Connecting a calendar, in a tab of its own. Only an .ics link works today.
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { CONNECTIONS_PATH, importCalendar, REFRESH_CHOICES } from '../lib/calendar';
import { docDraftKey, useDocTabs } from '../lib/docTabs';
import { Pick, Swatches, useCalendarError } from './calendarParts';
import { Credits } from './Credits';
import { useUnsaved } from './parts';
import { useSidePanel } from './SplitView';

const PROVIDERS = ['google', 'outlook', 'caldav', 'ics'] as const;
const FIRST = { name: '', url: '', color: '#16a34a', refresh: 60 };

export function useRefreshText() {
  const { t } = useTranslation();
  return (minutes: number) =>
    minutes % 60 === 0 ? t('calendar.connections.everyHours', { count: minutes / 60 }) : t('calendar.connections.everyMinutes', { count: minutes });
}

export function ConnectTab({ docKey }: { docKey: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const errMsg = useCalendarError();
  const refreshText = useRefreshText();
  const { close, update } = useDocTabs();
  const [form, setForm] = useState(FIRST);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const { overlay, width, resizer } = useSidePanel(root);
  useUnsaved(docDraftKey(docKey), JSON.stringify(form) !== JSON.stringify(FIRST));
  const set = (patch: Partial<typeof FIRST>) => setForm((f) => ({ ...f, ...patch }));
  const title = t('calendar.connections.connect');
  // The tab is named in the language on view.
  useEffect(() => update(docKey, { title }), [title]); // eslint-disable-line react-hooks/exhaustive-deps

  const canSave = !!form.name.trim() && /^(https?|webcal):\/\/\S+$/i.test(form.url.trim());
  const leave = (to: string) => {
    close(docKey);
    navigate(to);
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSave || busy) return;
    setBusy(true);
    setError(undefined);
    try {
      const created = await importCalendar({ name: form.name.trim(), url: form.url.trim(), color: form.color, refresh_minutes: form.refresh });
      leave(`${CONNECTIONS_PATH}?open=${created.id}`);
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };

  return (
    <div ref={setRoot} className="cb-split cb-reader" data-overlay={overlay || undefined}>
      <form className="cb-reader__body" onSubmit={save}>
        <article className="cb-reader__main" aria-label={title}>
          <div className="cb-readbar" data-editing>
            <span className="cb-muted">{title}</span>
            <div className="cb-readbar__end">
              <Button disabled={busy} onClick={() => leave(CONNECTIONS_PATH)}>{t('calendar.cancel')}</Button>
              <Button variant="primary" type="submit" disabled={busy || !canSave}>
                {busy ? t('calendar.connections.connecting') : t('calendar.connections.submit')}
              </Button>
            </div>
          </div>

          <div className="cb-column cb-form">
            {error && <p role="alert" className="cb-error">{error}</p>}
            <div className="cb-field">
              <span>{t('calendar.connections.from')}</span>
              <div className="cb-providers">
                {PROVIDERS.map((p) => (
                  <button key={p} type="button" aria-pressed={p === 'ics'} disabled={p !== 'ics'}>
                    <b>{t(`calendar.connections.providers.${p}.name`)}</b>
                    <small>{p === 'ics' ? t('calendar.connections.providers.ics.hint') : t('calendar.connections.soon')}</small>
                  </button>
                ))}
              </div>
            </div>
            <label className="cb-field">
              <span>{t('calendar.connections.name')}</span>
              <input autoFocus required maxLength={100} className="cb-input" value={form.name} onChange={(e) => set({ name: e.target.value })} />
            </label>
            <label className="cb-field">
              <span>{t('calendar.connections.url')}</span>
              <input required maxLength={2000} className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="https://…/basic.ics" value={form.url} onChange={(e) => set({ url: e.target.value })} />
              <small>{t('calendar.connections.urlHint')}</small>
            </label>
          </div>
          <Credits className="cb-credits" />
        </article>

        <aside className="cb-docside" aria-label={t('calendar.form.settings')} style={overlay ? undefined : { width }}>
          {resizer}
          <div className="cb-docside__scroll">
            <section>
              <h3>{t('calendar.connections.sync')}</h3>
              <p className="cb-muted">{t('calendar.connections.readOnlyNote')}</p>
              <Pick label={t('calendar.connections.interval')} value={form.refresh} options={REFRESH_CHOICES.map((m) => [m, refreshText(m)])} onChange={(v) => set({ refresh: Number(v) })} />
            </section>
            <section>
              <h3>{t('calendar.color')}</h3>
              <Swatches label={t('calendar.color')} value={form.color} onChange={(color) => set({ color })} />
            </section>
          </div>
        </aside>
      </form>
    </div>
  );
}
