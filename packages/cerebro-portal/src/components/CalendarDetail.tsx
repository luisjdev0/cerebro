// What the side panel of the calendar says about what was tapped: an entry, or a day.
import { useEffect, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import { ExternalLink, Pencil, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { useAuth } from '../lib/auth';
import { browserZone, clock, deleteEvent, getEvent, isConnected, isGroup, longDay, parseRepetition, type CalendarEvent, type CalendarRow, type Entry } from '../lib/calendar';
import { useLocale } from '../lib/i18n';
import { projectUrl } from '../lib/planner';
import { Dot, itemColor, useCalendarError, useCalendarName, useItemTitle } from './calendarParts';
import { Confirm } from './parts';
import { PanelFrame } from './SplitView';

/** "Monday 4 Jan, 09:00 – 10:00", or the days it covers. */
function useWhen() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  return (entry: Entry): string => {
    const { item } = entry;
    const start = item.start.slice(0, 10);
    const end = item.end.slice(0, 10);
    if (item.all_day) return start === end ? `${longDay(start, lang)} · ${t('calendar.allDay')}` : `${longDay(start, lang)} – ${longDay(end, lang)}`;
    const from = item.start.slice(11, 16);
    const to = item.end.slice(11, 16);
    if (start === end) return `${longDay(start, lang)}, ${from}${from === to ? '' : ` – ${to}`}`;
    return `${longDay(start, lang)}, ${from} – ${longDay(end, lang)}, ${to}`;
  };
}

function useRepeatText() {
  const { t } = useTranslation();
  return (rrule: string): string => {
    const r = parseRepetition(rrule, browserZone());
    if (r.repeat === 'none') return '';
    if (r.repeat === 'custom') return t('calendar.repeats.custom');
    return t(`calendar.repeats.${r.repeat}`, { count: Number(r.interval) });
  };
}

export function useReminderText() {
  const { t } = useTranslation();
  return (minutes: number): string => {
    if (minutes === 0) return t('calendar.reminder.atStart');
    if (minutes % 10080 === 0) return t('calendar.reminder.weeks', { count: minutes / 10080 });
    if (minutes % 1440 === 0) return t('calendar.reminder.days', { count: minutes / 1440 });
    if (minutes % 60 === 0) return t('calendar.reminder.hours', { count: minutes / 60 });
    return t('calendar.reminder.minutes', { count: minutes });
  };
}

export function EntryDetail({ entry, capped, calendar, onClose, onEdit, onDeleted }: {
  entry: Entry;
  capped: boolean;
  calendar: CalendarRow | undefined;
  onClose: () => void;
  onEdit: () => void;
  onDeleted: () => void;
}) {
  const { t } = useTranslation();
  const { canSee, isAdmin } = useAuth();
  const errMsg = useCalendarError();
  const when = useWhen();
  const repeatText = useRepeatText();
  const reminderText = useReminderText();
  const itemTitle = useItemTitle();
  const calendarName = useCalendarName();
  const { lang } = useLocale();
  const { item } = entry;
  const own = item.source === 'event' || item.source === 'external';
  const [event, setEvent] = useState<CalendarEvent | null>(null);
  const [error, setError] = useState<string>();
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // The list of a range carries no description, reminders or rule: they are read when it is opened.
  useEffect(() => {
    if (!own) return;
    let cancelled = false;
    getEvent(item.id).then((e) => !cancelled && setEvent(e), (e) => !cancelled && setError(errMsg(e)));
    return () => {
      cancelled = true;
    };
  }, [item.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const remove = async () => {
    setDeleting(true);
    setError(undefined);
    try {
      await deleteEvent(item.id);
      setAsking(false);
      onDeleted();
    } catch (e) {
      setAsking(false);
      setError(errMsg(e));
      setDeleting(false);
    }
  };

  const planner = item.source === 'task' || item.source === 'project' || item.source === 'stage';
  const location = item.location ?? event?.location;
  const connected = isConnected(calendar?.kind);
  const provider = connected ? t(`calendar.provider.${calendar!.kind}`) : '';
  // A series of a local calendar with dates changed on their own (from a device) can still be deleted whole.
  const localSeries = own && calendar?.kind === 'local' && calendar.editable && event?.read_only_reason === 'exceptions';
  // Why one of the person's own events has no Edit: the event itself, or its calendar.
  const readOnly =
    !own || item.editable
      ? null
      : event?.read_only_reason
        ? t(`calendar.reason.${localSeries ? 'exceptionsLocal' : event.read_only_reason}`, { defaultValue: event.read_only_detail ?? '' })
        : calendar?.kind === 'ics'
          ? t('calendar.readOnlyImported')
          : calendar?.read_only
            ? t('calendar.readOnlyCalendar')
            : null;

  return (
    <PanelFrame title={itemTitle(item)} onClose={onClose}>
      <div>
        <p className="cb-detail__text">{item.source === 'hook' ? longDay(entry.day, lang) : when(entry)}</p>
        {event?.rrule && <p className="cb-muted">{repeatText(event.rrule)}</p>}
        {entry.times && <p className="cb-muted">{t('calendar.runs', { count: entry.times.length })}{capped ? ` · ${t('calendar.moreRuns')}` : ''}</p>}
      </div>
      <p className="cb-detail__cal">
        <Dot color={itemColor(item)} /> {own ? (calendar ? calendarName(calendar) : item.calendar_name) : t(`calendar.source.${item.source}`)}
      </p>
      {item.project_name && item.source !== 'project' && <p className="cb-muted">{t('calendar.inProject', { name: item.project_name })}</p>}
      {item.status && <p className="cb-muted">{t(`calendar.status.${item.status}`, { defaultValue: item.status })}</p>}
      {(location || event?.description) && (
        <div>
          {location && <p className="cb-detail__text">{location}</p>}
          {event?.description && <p className="cb-detail__text cb-muted">{event.description}</p>}
        </div>
      )}
      {!!event?.reminder_minutes.length && <p className="cb-muted">{t('calendar.reminders', { list: event.reminder_minutes.map(reminderText).join(', ') })}</p>}
      {readOnly && <p className="cb-muted">{readOnly}</p>}
      {event?.sync_pending && <p className="cb-muted">{t('calendar.syncPending', { provider })}</p>}
      {entry.times && (
        <ul className="cb-times" aria-label={t('calendar.times')}>
          {entry.times.map((time, i) => (
            <li key={`${time}-${i}`}>{time}</li>
          ))}
        </ul>
      )}
      {error && <p role="alert" className="cb-error">{error}</p>}
      {own && (item.editable || localSeries) && (
        <div className="cb-buttons">
          {item.editable && (
            <Button onClick={onEdit}>
              <Pencil size={15} aria-hidden /> {t('calendar.edit')}
            </Button>
          )}
          <button type="button" className="cb-outline cb-outline--danger" onClick={() => setAsking(true)}>
            <Trash2 size={15} aria-hidden /> {t('calendar.delete')}
          </button>
        </div>
      )}
      {planner && item.project && canSee('planner') && (
        <Link className="cb-open" to={projectUrl(item.project)}>
          <ExternalLink size={14} aria-hidden /> {t('calendar.openPlanner')}
        </Link>
      )}
      {item.source === 'hook' && isAdmin && (
        <Link className="cb-open" to={`/schedules?open=${encodeURIComponent(item.id)}`}>
          <ExternalLink size={14} aria-hidden /> {t('calendar.openSchedule')}
        </Link>
      )}
      <Confirm
        open={asking}
        onOpenChange={setAsking}
        title={t('calendar.deleteTitle', { name: item.title })}
        description={`${item.recurring || localSeries ? t('calendar.deleteSeries') : t('calendar.deleteDesc')}${connected ? ` ${t('calendar.deleteAlsoAt', { provider })}` : ''}`}
        confirmLabel={t('calendar.delete')}
        cancelLabel={t('calendar.cancel')}
        isPending={deleting}
        onConfirm={() => void remove()}
      />
    </PanelFrame>
  );
}

export function DayDetail({ day, entries, capped, onClose, onSelect }: {
  day: string;
  entries: Entry[];
  capped: boolean;
  onClose: () => void;
  onSelect: (entry: Entry) => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const itemTitle = useItemTitle();
  return (
    <PanelFrame title={longDay(day, lang)} onClose={onClose}>
      {entries.length === 0 && <p className="cb-muted">{t('calendar.emptyDay')}</p>}
      <div className="cb-daylist">
        {entries.map((entry) => (
          <button key={entry.key} type="button" className="cb-chipev" style={{ '--cb-c': itemColor(entry.item) } as CSSProperties} onClick={() => onSelect(entry)}>
            {!entry.allDay && !isGroup(entry) && entry.starts && <b>{clock(entry.startMin)}</b>}
            <span>{itemTitle(entry.item)}</span>
            {isGroup(entry) && <em>×{entry.times!.length}{capped ? '+' : ''}</em>}
          </button>
        ))}
      </div>
    </PanelFrame>
  );
}
