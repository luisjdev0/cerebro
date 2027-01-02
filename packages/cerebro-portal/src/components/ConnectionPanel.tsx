// The side panel of a connected calendar: refresh it, rename it, recolour it, how often, which way it
// synchronizes, or remove it.
import { useState, type FormEvent } from 'react';
import { RefreshCw, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ago, deleteCalendar, isConnected, REFRESH_CHOICES, syncCalendar, updateCalendar, type CalendarRow, type SyncMode } from '../lib/calendar';
import { isUnsent } from '../lib/calendarSync';
import { useLocale } from '../lib/i18n';
import { useRefreshText } from './ConnectTab';
import { Pick, Swatches, useCalendarError } from './calendarParts';
import { Confirm, Facts, useUnsaved } from './parts';
import { PanelFrame } from './SplitView';

export function ConnectionPanel({ calendar, onClose, onChanged, onRemoved, onReconnect }: {
  calendar: CalendarRow;
  onClose: () => void;
  onChanged: () => void;
  onRemoved: () => void;
  onReconnect: () => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const errMsg = useCalendarError();
  const refreshText = useRefreshText();
  const connected = isConnected(calendar.kind);
  const provider = t(`calendar.provider.${calendar.kind}`);
  const saved = { name: calendar.name, color: calendar.color, refresh: calendar.refresh_minutes ?? 60, mode: calendar.sync_mode ?? ('read_only' as SyncMode) };
  const [form, setForm] = useState(saved);
  const [busy, setBusy] = useState<'save' | 'sync' | 'remove'>();
  const [error, setError] = useState<string>();
  const [asking, setAsking] = useState<'remove' | 'discard' | null>(null);
  const set = (patch: Partial<typeof saved>) => setForm((f) => ({ ...f, ...patch }));
  const changed = JSON.stringify(form) !== JSON.stringify(saved);
  useUnsaved(`calendar:${calendar.id}`, changed);

  const run = async (kind: 'save' | 'sync', action: () => Promise<unknown>) => {
    setBusy(kind);
    setError(undefined);
    try {
      await action();
      onChanged();
    } catch (e) {
      // Changes would be lost: ask, then send it again saying so.
      if (isUnsent(e)) setAsking('discard');
      else setError(errMsg(e));
    }
    setBusy(undefined);
  };
  const update = (discard: boolean) =>
    run('save', () =>
      updateCalendar(calendar.id, {
        name: form.name.trim(),
        color: form.color,
        refresh_minutes: form.refresh,
        ...(connected && form.mode !== saved.mode ? { sync_mode: form.mode, ...(discard ? { discard_pending: true } : {}) } : {}),
      }),
    );
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!changed || !form.name.trim()) return;
    if (form.mode === 'read_only' && saved.mode === 'two_way' && calendar.pending_changes > 0) setAsking('discard');
    else void update(false);
  };
  const remove = async () => {
    setBusy('remove');
    setError(undefined);
    try {
      await deleteCalendar(calendar.id);
      setAsking(null);
      onRemoved();
    } catch (e) {
      setAsking(null);
      setError(errMsg(e));
      setBusy(undefined);
    }
  };

  const intervals = REFRESH_CHOICES.includes(form.refresh) ? REFRESH_CHOICES : [...REFRESH_CHOICES, form.refresh].sort((a, b) => a - b);
  const facts: [string, string][] = [
    [t('calendar.connections.columns.provider'), provider],
    ...(connected ? [[t('calendar.connections.account'), calendar.account ?? '—'] as [string, string]] : []),
    ...(!connected || calendar.kind === 'caldav' ? [[t('calendar.connections.host'), calendar.source_host ?? '—'] as [string, string]] : []),
    [t('calendar.connections.eventCount'), calendar.events.toLocaleString(lang)],
    [t('calendar.connections.columns.last'), calendar.last_sync_at ? ago(calendar.last_sync_at, lang) : t('calendar.connections.never')],
    ...(calendar.pending_changes ? [[t('calendar.connections.pending'), calendar.pending_changes.toLocaleString(lang)] as [string, string]] : []),
  ];
  const removeNote = connected
    ? `${t('calendar.connections.removeConnected', { provider })}${calendar.pending_changes ? ` ${t('calendar.connections.lost', { count: calendar.pending_changes })}` : ''}`
    : t('calendar.connections.removeDesc');

  return (
    <PanelFrame title={calendar.name} onClose={onClose}>
      <Facts rows={facts} />
      {calendar.needs_reconnect && <p role="alert" className="cb-warn">{t('calendar.connections.reauth', { account: calendar.account })}</p>}
      {calendar.sync_error && !calendar.needs_reconnect && <p role="alert" className="cb-warn">{t('calendar.connections.syncError', { message: calendar.sync_error })}</p>}
      {calendar.manageable && (
        <div className="cb-buttons">
          {calendar.needs_reconnect ? (
            <Button variant="primary" onClick={onReconnect}>{t('calendar.connections.connectAgain')}</Button>
          ) : (
            <Button disabled={!!busy} onClick={() => void run('sync', () => syncCalendar(calendar.id))}>
              <RefreshCw size={15} aria-hidden />{' '}
              {busy === 'sync'
                ? t(connected ? 'calendar.connections.syncing' : 'calendar.connections.refreshing')
                : t(connected ? 'calendar.connections.syncNow' : 'calendar.connections.refresh')}
            </Button>
          )}
        </div>
      )}
      {error && <p role="alert" className="cb-error">{error}</p>}
      <form className="cb-form" onSubmit={save}>
        <label className="cb-field">
          <span>{t('calendar.connections.name')}</span>
          <input required maxLength={100} disabled={!calendar.manageable} className="cb-input" value={form.name} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <div className="cb-field">
          <span>{t('calendar.color')}</span>
          <Swatches label={t('calendar.color')} value={form.color} disabled={!calendar.manageable} onChange={(color) => set({ color })} />
        </div>
        {connected && (
          <div className="cb-field">
            <span>{t('calendar.connections.sync')}</span>
            <div className="cb-seg cb-seg--fill" role="group" aria-label={t('calendar.connections.sync')}>
              {(['two_way', 'read_only'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={form.mode === mode}
                  disabled={!calendar.manageable || (mode === 'two_way' && !calendar.remote_writable)}
                  onClick={() => set({ mode })}
                >
                  {t(`calendar.connections.mode.${mode}`)}
                </button>
              ))}
            </div>
            {!calendar.remote_writable && <small>{t('calendar.connections.notWritable')}</small>}
          </div>
        )}
        <Pick label={t('calendar.connections.interval')} disabled={!calendar.manageable} value={form.refresh} options={intervals.map((m) => [m, refreshText(m)])} onChange={(v) => set({ refresh: Number(v) })} />
        {calendar.manageable && (
          <div className="cb-buttons">
            <Button variant="primary" type="submit" disabled={!!busy || !changed || !form.name.trim()}>
              {busy === 'save' ? t('calendar.saving') : t('calendar.save')}
            </Button>
          </div>
        )}
      </form>
      {calendar.manageable && (
        <div className="cb-danger-zone">
          <button type="button" className="cb-outline cb-outline--danger" disabled={!!busy} onClick={() => setAsking('remove')}>
            <Trash2 size={15} aria-hidden /> {t('calendar.connections.remove')}
          </button>
        </div>
      )}
      <Confirm
        open={asking !== null}
        onOpenChange={(open) => !open && setAsking(null)}
        title={asking === 'discard' ? t('calendar.connections.discardTitle') : t('calendar.connections.removeTitle', { name: calendar.name })}
        description={asking === 'discard' ? t('calendar.connections.discardDesc', { provider }) : removeNote}
        confirmLabel={asking === 'discard' ? t('calendar.connections.discard') : t('calendar.connections.remove')}
        cancelLabel={t('calendar.cancel')}
        isPending={busy === 'remove'}
        onConfirm={() => {
          if (asking === 'remove') return void remove();
          setAsking(null);
          void update(true);
        }}
      />
    </PanelFrame>
  );
}
