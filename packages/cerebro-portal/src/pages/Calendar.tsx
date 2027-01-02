// Month and week of the person's calendar. The side bar holds the calendars and, when something is
// tapped, what it is; tapping it again closes it.
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, Sheet, usePhone } from 'tabdeck-ui';
import { DayDetail, EntryDetail } from '../components/CalendarDetail';
import { MonthView, WeekView } from '../components/CalendarGrid';
import { Dot, SOURCE_COLORS, useCalendarName, useHiddenCalendars } from '../components/calendarParts';
import { Credits } from '../components/Credits';
import { defaultCalendar } from '../components/EventTab';
import { NewEventPanel } from '../components/NewEventPanel';
import { Confirm, useUnsaved } from '../components/parts';
import { useSidePanel } from '../components/SplitView';
import { useFirstWeekday } from '../lib/preferences';
import { useAuth } from '../lib/auth';
import {
  CONNECTIONS_PATH,
  entriesByDay,
  eventUrl,
  isDay,
  isWritten,
  listCalendars,
  listItems,
  loadRuns,
  newEventForm,
  ownItems,
  rangeTitle,
  shiftDate,
  viewDays,
  visibilityKey,
  type CalendarRow,
  type Entry,
  type Item,
  type Picked,
  type Source,
  type View,
} from '../lib/calendar';
import { useEventDraft } from '../lib/eventDraft';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';
import { today } from '../lib/planner';

type Loaded = { key: string; items: Item[]; capped: Set<string>; truncated: boolean; unavailable: Source[] };
/** `day` alone is the list of a day; with `key`, one of its entries. */
type Selected = { day: string; key?: string };
type Choice = [key: string, label: string, color: string];

export function Calendar() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const { isAdmin, session } = useAuth();
  const fresh = useEventDraft(session?.name ?? '');
  const navigate = useNavigate();
  const phone = usePhone();
  const calendarName = useCalendarName();
  const [hidden, toggle] = useHiddenCalendars();
  const [params, setParams] = useSearchParams();
  const now = today();
  const askedView = params.get('view');
  const view: View = askedView === 'week' || askedView === 'day' ? askedView : 'month';
  const asked = params.get('date');
  const date = isDay(asked) ? asked : now;
  const firstWeekday = useFirstWeekday();
  const days = useMemo(() => viewDays(view, date, firstWeekday), [view, date, firstWeekday]);

  const [calendars, setCalendars] = useState<CalendarRow[]>([]);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState(false);
  const [selected, setSelected] = useState<Selected | null>(null);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const side = useSidePanel(root);
  const overlay = side.overlay || phone;
  const latest = useRef(0);

  const runsWanted = isAdmin && !hidden.includes('hook');
  const rangeKey = `${days[0]}/${days[days.length - 1]}/${runsWanted}`;
  const reload = useCallback(async () => {
    const mine = ++latest.current;
    const range = { start: days[0]!, end: days[days.length - 1]! };
    try {
      // The calendars first: asking for them creates "My events" the first time.
      const list = await listCalendars();
      const [found, runs] = await Promise.all([
        listItems(range, ['event', 'external', 'task', 'project', 'stage']),
        runsWanted ? loadRuns(days, today(), (r) => listItems(r, ['hook'])) : null,
      ]);
      if (mine !== latest.current) return;
      setCalendars(list);
      const items = ownItems(found.items, list);
      setLoaded({
        key: rangeKey,
        items: runs ? [...items, ...runs.items] : items,
        capped: runs?.capped ?? new Set(),
        truncated: found.truncated,
        unavailable: [...found.unavailable, ...(runs?.unavailable ? (['hook'] as const) : [])],
      });
      setError(false);
    } catch {
      if (mine === latest.current) setError(true);
    }
  }, [rangeKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => void reload(), [reload]);
  useEffect(() => setSelected(null), [days[0], view]); // eslint-disable-line react-hooks/exhaustive-deps

  const visible = useMemo(() => (loaded?.items ?? []).filter((item) => !hidden.includes(visibilityKey(item))), [loaded, hidden]);
  const entries = useMemo(() => entriesByDay(visible, days), [visible, days]);
  const capped = loaded?.capped ?? new Set<string>();

  const patch = (next: { view?: View; date?: string }) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        const v = next.view ?? view;
        const d = next.date ?? date;
        if (v !== 'month') n.set('view', v);
        else n.delete('view');
        if (d === now) n.delete('date');
        else n.set('date', d);
        return n;
      },
      { replace: true },
    );

  // The new event written at the side, if any.
  const writing = fresh.draft?.place === 'panel' ? fresh.draft.form : null;
  const written = writing !== null && isWritten(writing);
  useUnsaved('calendar:new-event', written);
  // The calendars may arrive after the form was opened.
  useEffect(() => {
    if (writing && !writing.calendarId && defaultCalendar(calendars)) fresh.update({ calendarId: defaultCalendar(calendars) });
  }, [writing, calendars]); // eslint-disable-line react-hooks/exhaustive-deps
  /** What to do once the person agrees to lose what they wrote. */
  const [discarding, setDiscarding] = useState<(() => void) | null>(null);
  const leaveNew = (then: () => void = () => undefined) => {
    const go = () => {
      if (writing) fresh.clear();
      then();
    };
    if (written) setDiscarding(() => go);
    else go();
  };
  const write = (picked: Picked) => {
    setSelected(null);
    // What was already written stays, in the panel or left in a tab: only the times change.
    fresh.set({ ...(fresh.draft?.form ?? newEventForm(picked.startDate, defaultCalendar(calendars))), ...picked }, 'panel');
  };
  const expand = () => {
    if (!writing) return;
    fresh.set(writing, 'tab');
    navigate(eventUrl('new'), { state: { docTitle: t('calendar.newEvent') } });
  };

  const day = selected ? (entries.get(selected.day) ?? []) : [];
  const entry = selected?.key ? day.find((e) => e.key === selected.key) : undefined;
  const showDay = selected !== null && !selected.key;
  const open = writing !== null || !!entry || showDay;
  const selectedMark = entry ? entry.key : showDay ? `day:${selected.day}` : null;
  // A long event has the same key on each of its days: any of them closes it.
  const select = (next: Entry) => leaveNew(() => setSelected((current) => (current?.key === next.key ? null : { day: next.day, key: next.key })));
  const selectDay = (value: string) => leaveNew(() => setSelected((current) => (current?.day === value && !current.key ? null : { day: value })));
  const close = () => (writing ? leaveNew() : setSelected(null));
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape' && !e.defaultPrevented && open && e.currentTarget.contains(e.target as Node)) close();
  };

  // A new event starts on the day being looked at.
  const create = () => {
    const inMonth = date.slice(0, 7) === now.slice(0, 7) ? now : `${date.slice(0, 7)}-01`;
    const start = selected?.day ?? (view === 'month' ? inMonth : days.includes(now) ? now : days[0]!);
    const { allDay, startDate, startTime, endDate, endTime } = newEventForm(start, '');
    write({ allDay, startDate, startTime, endDate, endTime });
  };
  useIntent('calendar', () => setTimeout(create));

  const detail = writing ? (
    <NewEventPanel
      form={writing}
      update={fresh.update}
      calendars={calendars}
      onClose={close}
      onExpand={expand}
      onCreated={() => {
        fresh.clear();
        if (!days.includes(writing.startDate)) patch({ date: writing.startDate });
        void reload();
      }}
    />
  ) : entry ? (
    <EntryDetail
      key={entry.key}
      entry={entry}
      capped={capped.has(entry.day)}
      calendar={calendars.find((c) => c.id === entry.item.calendar_id)}
      onClose={close}
      onEdit={() => navigate(eventUrl(entry.item.id), { state: { docTitle: entry.item.title } })}
      onDeleted={() => {
        close();
        void reload();
      }}
    />
  ) : showDay ? (
    <DayDetail day={selected.day} entries={day} capped={capped.has(selected.day)} onClose={close} onSelect={select} />
  ) : null;

  const calendarChoice = (c: CalendarRow): Choice => [`cal:${c.id}`, calendarName(c), c.color];
  const choices: Choice[] = [
    ...calendars.filter((c) => c.kind === 'local').map(calendarChoice),
    ['task', t('calendar.sources.task'), SOURCE_COLORS.task],
    ['project', t('calendar.sources.project'), SOURCE_COLORS.project],
    ...(isAdmin ? [['hook', t('calendar.sources.hook'), SOURCE_COLORS.hook] as Choice] : []),
    ...calendars.filter((c) => c.kind !== 'local').map(calendarChoice),
  ];
  const calendarList = (
    <section className="cb-callist" aria-label={t('calendar.calendars')}>
      <h3>{t('calendar.calendars')}</h3>
      {choices.map(([key, label, color]) => (
        <label key={key}>
          <input type="checkbox" checked={!hidden.includes(key)} onChange={() => toggle(key)} />
          <Dot color={color} />
          <span>{label}</span>
        </label>
      ))}
    </section>
  );

  return (
    <div ref={setRoot} className="cb-split cb-cal" data-overlay={overlay || undefined} onKeyDown={onKeyDown}>
      <div className="cb-cal__main" inert={overlay && !phone && open}>
        <div className="cb-cal__bar">
          <div className="cb-cal__nav">
            <Button aria-label={t(`calendar.previous.${view}`)} title={t(`calendar.previous.${view}`)} onClick={() => patch({ date: shiftDate(view, date, -1) })}>
              <ChevronLeft size={16} aria-hidden />
            </Button>
            <Button aria-label={t(`calendar.next.${view}`)} title={t(`calendar.next.${view}`)} onClick={() => patch({ date: shiftDate(view, date, 1) })}>
              <ChevronRight size={16} aria-hidden />
            </Button>
            <Button onClick={() => patch({ date: now })}>{t('calendar.today')}</Button>
          </div>
          <h1 tabIndex={-1}>{rangeTitle(view, date, lang, firstWeekday)}</h1>
          <div className="cb-cal__end">
            <div className="cb-seg" role="group" aria-label={t('calendar.view')}>
              {(['month', 'week', 'day'] as const).map((v) => (
                <button key={v} type="button" aria-pressed={view === v} onClick={() => patch({ view: v, date: v === 'day' ? selected?.day : undefined })}>
                  {t(`calendar.views.${v}`)}
                </button>
              ))}
            </div>
            <Button variant="primary" onClick={create}>
              <Plus size={15} aria-hidden /> {t('calendar.newEvent')}
            </Button>
          </div>
        </div>

        {error && (
          <p role="alert" className="cb-error cb-cal__note">
            {t('calendar.errors.load')} <button type="button" className="cb-link" onClick={() => void reload()}>{t('calendar.retry')}</button>
          </p>
        )}
        {calendars.some((c) => c.needs_reconnect) && (
          <p className="cb-muted cb-cal__note">
            {t('calendar.needsReconnect')} <Link className="cb-link" to={CONNECTIONS_PATH}>{t('nav.connections')}</Link>
          </p>
        )}
        {loaded?.truncated && <p className="cb-muted cb-cal__note">{t('calendar.truncated')}</p>}
        {!!loaded?.unavailable.length && <p className="cb-muted cb-cal__note">{t('calendar.unavailable')}</p>}
        <div className="cb-cal__grid" aria-busy={loaded?.key !== rangeKey}>
          {view === 'month' ? (
            <MonthView days={days} entries={entries} today={now} selected={selectedMark} capped={capped} month={date.slice(0, 7)} phone={phone} onSelect={select} onDay={selectDay} />
          ) : (
            <WeekView days={days} entries={entries} today={now} selected={selectedMark} capped={capped} onSelect={select} draft={writing} onPick={write} />
          )}
        </div>
        {overlay && calendarList}
        <Credits className="cb-credits" />
      </div>

      {!overlay && (
        <aside className="cb-calside" style={{ width: side.width }} aria-label={detail ? t('calendar.details') : t('calendar.calendars')}>
          {side.resizer}
          {detail ?? <div className="cb-drawer__body">{calendarList}</div>}
        </aside>
      )}
      {overlay && !phone && detail && (
        <aside className="cb-drawer" role="dialog" aria-modal aria-label={t('calendar.details')}>
          {detail}
        </aside>
      )}
      {phone && detail && (
        <Sheet key={writing ? 'screen' : 'sheet'} mode={writing ? 'screen' : 'sheet'} label={writing ? t('calendar.newEvent') : t('calendar.details')} onClose={close} onBack={close}>
          <div className="cb-split cb-drawer cb-phonepanel">{detail}</div>
        </Sheet>
      )}
      <Confirm
        open={discarding !== null}
        onOpenChange={(next) => !next && setDiscarding(null)}
        title={t('calendar.discardTitle')}
        description={t('calendar.discardDesc')}
        confirmLabel={t('calendar.discard')}
        cancelLabel={t('calendar.cancel')}
        onConfirm={() => {
          discarding?.();
          setDiscarding(null);
        }}
      />
    </div>
  );
}
