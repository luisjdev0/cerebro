// Writing an event, new or saved, in a tab of its own: what it is in the middle; where it is kept,
// how it repeats and when it warns in the side column.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { useFirstWeekday } from '../lib/preferences';
import {
  CALENDAR_PATH,
  createBody,
  createEvent,
  eventProblem,
  formFromEvent,
  FREQUENCIES,
  getEvent,
  isConnected,
  isWritten,
  listCalendars,
  MAX_REMINDERS,
  moveStart,
  newEventForm,
  REMINDER_CHOICES,
  updateBody,
  updateEvent,
  WEEKDAYS,
  weekdayShort,
  addDays,
  browserZone,
  type CalendarEvent,
  type CalendarRow,
  type Ends,
  type EventForm,
  type Repeat,
} from '../lib/calendar';
import { useAuth } from '../lib/auth';
import { docDraftKey, useDocTabs } from '../lib/docTabs';
import { readEventDraft, useEventDraft } from '../lib/eventDraft';
import { useLocale } from '../lib/i18n';
import { today } from '../lib/planner';
import { timeZones } from '../lib/schedules';
import { useReminderText } from './CalendarDetail';
import { Pick, useCalendarError, useCalendarName } from './calendarParts';
import { Credits } from './Credits';
import { DateField } from './DateField';
import { Skeleton } from './listParts';
import { useUnsaved } from './parts';
import { useSidePanel } from './SplitView';

type Update = (patch: Partial<EventForm>) => void;

let closing: ReturnType<typeof setTimeout> | undefined;

export const defaultCalendar = (calendars: CalendarRow[]) => {
  const writable = calendars.filter((c) => c.editable);
  return (writable.find((c) => c.is_default) ?? writable[0])?.id ?? '';
};

const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <label className="cb-field">
    <span>{label}</span>
    {children}
  </label>
);

export function Repetition({ form, update }: { form: EventForm; update: Update }) {
  const firstWeekday = useFirstWeekday();
  const { t } = useTranslation();
  const { lang } = useLocale();
  const repeating = form.repeat !== 'none' && form.repeat !== 'custom';
  return (
    <section>
      <h3>{t('calendar.form.repetition')}</h3>
      <Pick
        label={t('calendar.form.repeats')}
        value={form.repeat}
        options={[
          ['none', t('calendar.form.every.none')],
          ...FREQUENCIES.map((f): [string, string] => [f, t(`calendar.form.every.${f}`)]),
          ['custom', t('calendar.form.every.custom')],
        ]}
        onChange={(value) => update({ repeat: value as Repeat })}
      />
      {form.repeat === 'custom' && (
        <Field label={t('calendar.form.rule')}>
          <input className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="FREQ=MONTHLY;BYDAY=-1FR" value={form.rule} onChange={(e) => update({ rule: e.target.value })} />
          <small>{t('calendar.form.ruleHint')}</small>
        </Field>
      )}
      {repeating && (
        <>
          <Field label={t(`calendar.form.interval.${form.repeat as 'daily'}`)}>
            <input type="number" className="cb-input" min={1} max={999} value={form.interval} onChange={(e) => update({ interval: e.target.value })} />
          </Field>
          {form.repeat === 'weekly' && (
            <div className="cb-field" role="group" aria-label={t('calendar.form.weekdays')}>
              <span>{t('calendar.form.weekdays')}</span>
              <div className="cb-chips">
                {WEEKDAYS.map((_, n) => {
                  // Monday first, or Sunday first.
                  const i = (n + 6 + firstWeekday) % 7;
                  const code = WEEKDAYS[i]!;
                  return (
                  <button
                    key={code}
                    type="button"
                    aria-pressed={form.weekdays.includes(code)}
                    onClick={() => update({ weekdays: form.weekdays.includes(code) ? form.weekdays.filter((d) => d !== code) : [...form.weekdays, code] })}
                  >
                    {/* 2024-01-01 was a Monday. */}
                    {weekdayShort(addDays('2024-01-01', i), lang)}
                  </button>
                  );
                })}
              </div>
            </div>
          )}
          <Pick
            label={t('calendar.form.ends')}
            value={form.ends}
            options={[['never', t('calendar.form.never')], ['until', t('calendar.form.onDate')], ['count', t('calendar.form.afterTimes')]]}
            onChange={(value) => update({ ends: value as Ends })}
          />
          {form.ends === 'until' && <DateField label={t('calendar.form.until')} value={form.until} onChange={(until) => update({ until })} />}
          {form.ends === 'count' && (
            <Field label={t('calendar.form.times')}>
              <input type="number" className="cb-input" min={1} max={5000} value={form.count} onChange={(e) => update({ count: e.target.value })} />
            </Field>
          )}
        </>
      )}
    </section>
  );
}

export function Reminders({ form, update }: { form: EventForm; update: Update }) {
  const { t } = useTranslation();
  const text = useReminderText();
  const options = (current: number | null): [string | number, string][] => {
    const all = current === null || REMINDER_CHOICES.includes(current) ? REMINDER_CHOICES : [...REMINDER_CHOICES, current].sort((a, b) => a - b);
    return [['', t('calendar.reminder.none')], ...all.map((m): [number, string] => [m, text(m)])];
  };
  const change = (index: number, value: string) => {
    const next = value === '' ? form.reminders.filter((_, i) => i !== index) : form.reminders.map((m, i) => (i === index ? Number(value) : m));
    update({ reminders: [...new Set(next)] });
  };
  return (
    <section>
      <h3>{t('calendar.form.reminder')}</h3>
      {form.reminders.length === 0 ? (
        <Pick label={t('calendar.form.warn')} value="" options={options(null)} onChange={(v) => v !== '' && update({ reminders: [Number(v)] })} />
      ) : (
        form.reminders.map((minutes, i) => (
          <div key={minutes} className="cb-row cb-row--end">
            <div className="cb-row__grow">
              <Pick label={t('calendar.form.warn')} hideLabel={i > 0} value={minutes} options={options(minutes)} onChange={(v) => change(i, v)} />
            </div>
            <button type="button" className="cb-icon" aria-label={t('calendar.form.removeReminder')} title={t('calendar.form.removeReminder')} onClick={() => change(i, '')}>
              <X size={14} aria-hidden />
            </button>
          </div>
        ))
      )}
      {form.reminders.length > 0 && form.reminders.length < MAX_REMINDERS && (
        <button
          type="button"
          className="cb-outline"
          onClick={() => update({ reminders: [...form.reminders, REMINDER_CHOICES.find((m) => !form.reminders.includes(m))!] })}
        >
          <Plus size={14} aria-hidden /> {t('calendar.form.addReminder')}
        </button>
      )}
      <p className="cb-muted">{t('calendar.form.reminderNote')}</p>
    </section>
  );
}

export function EventFields({ form, update, autoFocus, rows = 14 }: { form: EventForm; update: Update; autoFocus: boolean; rows?: number }) {
  const { t } = useTranslation();
  const problem = eventProblem(form);
  return (
    <>
      <Field label={t('calendar.form.title')}>
        <input autoFocus={autoFocus} required maxLength={500} className="cb-input" value={form.title} onChange={(e) => update({ title: e.target.value })} />
      </Field>
      <div className="cb-when" data-allday={form.allDay || undefined}>
        <DateField label={t('calendar.form.start')} required value={form.startDate} onChange={(d) => update(moveStart(form, d, form.startTime))} />
        {!form.allDay && (
          <Field label={t('calendar.form.startTime')}>
            <input type="time" className="cb-input" value={form.startTime} onChange={(e) => update(moveStart(form, form.startDate, e.target.value))} />
          </Field>
        )}
        <DateField label={t('calendar.form.end')} required value={form.endDate} onChange={(endDate) => update({ endDate })} />
        {!form.allDay && (
          <Field label={t('calendar.form.endTime')}>
            <input type="time" className="cb-input" value={form.endTime} onChange={(e) => update({ endTime: e.target.value })} />
          </Field>
        )}
      </div>
      {problem === 'order' && <p role="alert" className="cb-error">{t('calendar.form.order')}</p>}
      <label className="cb-check">
        <input type="checkbox" checked={form.allDay} onChange={(e) => update({ allDay: e.target.checked })} />
        {t('calendar.allDay')}
      </label>
      {!form.allDay && form.timezone !== browserZone() && (
        <Pick label={t('calendar.form.timezone')} value={form.timezone} options={timeZones(form.timezone).map((z) => [z, z])} onChange={(timezone) => update({ timezone })} />
      )}
      <Field label={t('calendar.form.location')}>
        <input maxLength={1000} className="cb-input" value={form.location} onChange={(e) => update({ location: e.target.value })} />
      </Field>
      <Field label={t('calendar.form.description')}>
        <textarea className="cb-input" rows={rows} maxLength={20000} value={form.description} onChange={(e) => update({ description: e.target.value })} />
      </Field>
    </>
  );
}

export function SaveIn({ form, update, calendars, original }: { form: EventForm; update: Update; calendars: CalendarRow[]; original: CalendarEvent | null }) {
  const { t } = useTranslation();
  const calendarName = useCalendarName();
  const writable = calendars.filter((c) => c.editable);
  const kept = calendars.find((c) => c.id === form.calendarId);
  // An event that is at a provider stays in its calendar.
  const fixed = !!original && isConnected(calendars.find((c) => c.id === original.calendar_id)?.kind);
  return (
    <section>
      <h3>{t('calendar.form.saveIn')}</h3>
      <Pick label={t('calendar.form.calendar')} disabled={fixed} value={form.calendarId} options={writable.map((c) => [c.id, calendarName(c)])} onChange={(calendarId) => update({ calendarId })} />
      {kept && isConnected(kept.kind) && (
        <p className="cb-muted">
          {t(fixed ? 'calendar.form.cannotMove' : 'calendar.form.alsoAt', { provider: t(`calendar.provider.${kept.kind}`) })}
        </p>
      )}
    </section>
  );
}

function Editor({ docKey, original, calendars }: { docKey: string; original: CalendarEvent | null; calendars: CalendarRow[] }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const errMsg = useCalendarError();
  const { close } = useDocTabs();
  const owner = useAuth().session?.name ?? '';
  const shared = useEventDraft(owner);
  const [initial] = useState(() => (original ? formFromEvent(original) : newEventForm(today(), defaultCalendar(calendars))));
  const [local, setLocal] = useState<EventForm>(initial);
  // A new event is the one the calendar's side panel writes too.
  const form = original ? local : (shared.draft?.form ?? initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const { overlay, width, resizer } = useSidePanel(root);
  const update: Update = (patch) => (original ? setLocal((f) => ({ ...f, ...patch })) : shared.update(patch));
  useUnsaved(docDraftKey(docKey), original ? JSON.stringify(form) !== JSON.stringify(initial) : isWritten(form));
  useEffect(() => {
    if (original) return;
    clearTimeout(closing);
    if (!readEventDraft(owner)) shared.set(initial, 'tab');
    return () => {
      // Closing the tab drops what it held; deferred, so that mounting again at once keeps it.
      closing = setTimeout(() => readEventDraft(owner)?.place === 'tab' && shared.clear());
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const unchanged = original !== null && Object.keys(updateBody(form, initial)).length === 0;
  const problem = eventProblem(form);
  const canSave = !unchanged && problem === null;

  const leave = (to: string) => {
    if (!original) shared.clear();
    close(docKey);
    navigate(to);
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSave || busy) return;
    setBusy(true);
    setError(undefined);
    try {
      if (original) await updateEvent(original.id, updateBody(form, initial));
      else await createEvent(createBody(form));
      leave(`${CALENDAR_PATH}?date=${form.startDate}`);
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };
  const title = original ? t('calendar.editEvent') : t('calendar.newEvent');

  return (
    <div ref={setRoot} className="cb-split cb-reader" data-overlay={overlay || undefined}>
      <form className="cb-reader__body" onSubmit={save}>
        <article className="cb-reader__main" aria-label={title}>
          <div className="cb-readbar" data-editing>
            <span className="cb-muted">{title}</span>
            <div className="cb-readbar__end">
              <Button disabled={busy} onClick={() => leave(CALENDAR_PATH)}>{t('calendar.cancel')}</Button>
              <Button variant="primary" type="submit" disabled={busy || !canSave}>
                {busy ? t('calendar.saving') : original ? t('calendar.save') : t('calendar.create')}
              </Button>
            </div>
          </div>

          <div className="cb-column cb-form">
            {error && <p role="alert" className="cb-error">{error}</p>}
            {original?.rrule && <p className="cb-note">{t('calendar.form.series')}</p>}
            <EventFields form={form} update={update} autoFocus={!original} />
          </div>
          <Credits className="cb-credits" />
        </article>

        <aside className="cb-docside" aria-label={t('calendar.form.settings')} style={overlay ? undefined : { width }}>
          {resizer}
          <div className="cb-docside__scroll">
            <SaveIn form={form} update={update} calendars={calendars} original={original} />
            <Repetition form={form} update={update} />
            {problem === 'repeat' && <p role="alert" className="cb-error cb-sideerror">{t('calendar.form.repeatProblem')}</p>}
            <Reminders form={form} update={update} />
          </div>
        </aside>
      </form>
    </div>
  );
}

export function EventTab({ docKey }: { docKey: string }) {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const { docs, update, close } = useDocTabs();
  const ref = docs[docKey]?.ref;
  const isNew = ref === 'new';
  const [data, setData] = useState<{ event: CalendarEvent | null; calendars: CalendarRow[] } | null>(null);
  const [problem, setProblem] = useState<string>();

  const load = () => {
    if (!ref) return () => undefined;
    let cancelled = false;
    setProblem(undefined);
    Promise.all([listCalendars(), isNew ? null : getEvent(ref)]).then(
      ([calendars, event]) => {
        if (cancelled) return;
        // Someone else's event is not shown, whatever the server answers.
        if (event && !calendars.some((c) => c.id === event.calendar_id)) return setProblem(t('calendar.errors.missing'));
        setData({ calendars, event });
      },
      (e) => !cancelled && setProblem(errMsg(e)),
    );
    return () => {
      cancelled = true;
    };
  };
  useEffect(load, [ref]); // eslint-disable-line react-hooks/exhaustive-deps
  // The tab is named after what it holds, in the language on view.
  const title = isNew ? t('calendar.newEvent') : data?.event?.title;
  useEffect(() => {
    if (title) update(docKey, { title });
  }, [title]); // eslint-disable-line react-hooks/exhaustive-deps

  const readOnly = data?.event && !data.event.editable;
  if (data && !readOnly) return <Editor docKey={docKey} original={data.event} calendars={data.calendars} />;
  return (
    <div className="cb-split cb-reader">
      <div className="cb-reader__notice">
        {problem || readOnly ? (
          <>
            <h1>{problem ?? (data?.event?.read_only_reason ? t(`calendar.reason.${data.event.read_only_reason === 'exceptions' && data.calendars.find((c) => c.id === data.event!.calendar_id)?.kind === 'local' ? 'exceptionsLocal' : data.event.read_only_reason}`, { defaultValue: data.event.read_only_detail ?? '' }) : t('calendar.readOnlyCalendar'))}</h1>
            <div className="cb-reader__actions">
              {problem && <Button onClick={load}>{t('calendar.retry')}</Button>}
              <Button onClick={() => close(docKey)}>{t('calendar.closeTab')}</Button>
            </div>
          </>
        ) : (
          <Skeleton rows={6} />
        )}
      </div>
    </div>
  );
}
