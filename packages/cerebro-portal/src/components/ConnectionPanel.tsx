// The side panel of a connected calendar: refresh it, rename it, recolour it, how often, or remove it.
import { useState, type FormEvent } from 'react';
import { RefreshCw, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ago, deleteCalendar, REFRESH_CHOICES, syncCalendar, updateCalendar, type CalendarRow } from '../lib/calendar';
import { useLocale } from '../lib/i18n';
import { useRefreshText } from './ConnectTab';
import { Pick, Swatches, useCalendarError } from './calendarParts';
import { Confirm, Facts, useUnsaved } from './parts';
import { PanelFrame } from './SplitView';

export function ConnectionPanel({ calendar, onClose, onChanged, onRemoved }: {
  calendar: CalendarRow;
  onClose: () => void;
  onChanged: () => void;
  onRemoved: () => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const errMsg = useCalendarError();
  const refreshText = useRefreshText();
  const saved = { name: calendar.name, color: calendar.color, refresh: calendar.refresh_minutes ?? 60 };
  const [form, setForm] = useState(saved);
  const [busy, setBusy] = useState<'save' | 'sync' | 'remove'>();
  const [error, setError] = useState<string>();
  const [asking, setAsking] = useState(false);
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
      setError(errMsg(e));
    }
    setBusy(undefined);
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!changed || !form.name.trim()) return;
    void run('save', () => updateCalendar(calendar.id, { name: form.name.trim(), color: form.color, refresh_minutes: form.refresh }));
  };
  const remove = async () => {
    setBusy('remove');
    setError(undefined);
    try {
      await deleteCalendar(calendar.id);
      setAsking(false);
      onRemoved();
    } catch (e) {
      setAsking(false);
      setError(errMsg(e));
      setBusy(undefined);
    }
  };

  const intervals = REFRESH_CHOICES.includes(form.refresh) ? REFRESH_CHOICES : [...REFRESH_CHOICES, form.refresh].sort((a, b) => a - b);

  return (
    <PanelFrame title={calendar.name} onClose={onClose}>
      <Facts
        rows={[
          [t('calendar.connections.columns.provider'), t('calendar.connections.link')],
          [t('calendar.connections.host'), calendar.source_host ?? '—'],
          [t('calendar.connections.eventCount'), calendar.events.toLocaleString(lang)],
          [t('calendar.connections.columns.last'), calendar.last_sync_at ? ago(calendar.last_sync_at, lang) : t('calendar.connections.never')],
        ]}
      />
      {calendar.sync_error && <p role="alert" className="cb-warn">{t('calendar.connections.syncError', { message: calendar.sync_error })}</p>}
      {calendar.manageable && (
        <div className="cb-buttons">
          <Button disabled={!!busy} onClick={() => void run('sync', () => syncCalendar(calendar.id))}>
            <RefreshCw size={15} aria-hidden /> {busy === 'sync' ? t('calendar.connections.refreshing') : t('calendar.connections.refresh')}
          </Button>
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
          <button type="button" className="cb-outline cb-outline--danger" disabled={!!busy} onClick={() => setAsking(true)}>
            <Trash2 size={15} aria-hidden /> {t('calendar.connections.remove')}
          </button>
        </div>
      )}
      <Confirm
        open={asking}
        onOpenChange={setAsking}
        title={t('calendar.connections.removeTitle', { name: calendar.name })}
        description={t('calendar.connections.removeDesc')}
        confirmLabel={t('calendar.connections.remove')}
        cancelLabel={t('calendar.cancel')}
        isPending={busy === 'remove'}
        onConfirm={() => void remove()}
      />
    </PanelFrame>
  );
}
