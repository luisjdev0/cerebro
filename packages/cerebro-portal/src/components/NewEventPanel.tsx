// A new event written beside the calendar. It can go on in a tab of its own, with what was typed.
import { useState, type FormEvent } from 'react';
import { Maximize2, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, usePhone } from 'tabdeck-ui';
import { createBody, createEvent, eventProblem, type CalendarRow, type EventForm } from '../lib/calendar';
import { useCalendarError } from './calendarParts';
import { EventFields, Reminders, Repetition, SaveIn } from './EventTab';

export function NewEventPanel({ form, update, calendars, onClose, onExpand, onCreated }: {
  form: EventForm;
  update: (patch: Partial<EventForm>) => void;
  calendars: CalendarRow[];
  onClose: () => void;
  onExpand: () => void;
  onCreated: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const phone = usePhone();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const problem = eventProblem(form);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (problem !== null || busy) return;
    setBusy(true);
    setError(undefined);
    try {
      await createEvent(createBody(form));
      onCreated();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };

  return (
    <form className="cb-newevent" aria-label={t('calendar.newEvent')} onSubmit={save}>
      <div className="cb-drawer__head">
        <h2>{t('calendar.newEvent')}</h2>
        <button type="button" className="cb-icon" aria-label={t('ui.closePanel')} title={t('ui.closePanel')} onClick={onClose}>
          <X size={16} aria-hidden />
        </button>
      </div>
      <div className="cb-drawer__body cb-form">
        <button type="button" className="cb-link cb-newevent__expand" onClick={onExpand}>
          <Maximize2 size={13} aria-hidden /> {t('calendar.openInTab')}
        </button>
        {error && <p role="alert" className="cb-error">{error}</p>}
        <EventFields form={form} update={update} autoFocus={!phone} rows={8} />
        <div className="cb-newevent__more">
          <SaveIn form={form} update={update} calendars={calendars} original={null} />
          <Repetition form={form} update={update} />
          {problem === 'repeat' && <p role="alert" className="cb-error cb-sideerror">{t('calendar.form.repeatProblem')}</p>}
          <Reminders form={form} update={update} />
        </div>
      </div>
      <div className="cb-drawer__foot">
        <Button disabled={busy} onClick={onClose}>{t('calendar.cancel')}</Button>
        <Button variant="primary" type="submit" disabled={busy || problem !== null}>
          {busy ? t('calendar.saving') : t('calendar.create')}
        </Button>
      </div>
    </form>
  );
}
