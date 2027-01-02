// The calendar screens: the API of cerebro-calendar and the pure date, grid and form logic. Days are
// `YYYY-MM-DD` strings and times wall-clock minutes of the browser's zone, which is the zone the server is
// asked to answer in: placing an item never needs a Date of the local clock.
import { api } from './api';

const BASE = '/calendar';
const enc = encodeURIComponent;

export const CALENDAR_PATH = '/calendar';
export const CONNECTIONS_PATH = '/calendar/connections';
export const eventUrl = (ref: string) => `${CALENDAR_PATH}?edit=${enc(ref)}`;
export const connectUrl = (ref = 'new') => `${CONNECTIONS_PATH}?connect=${enc(ref)}`;

export type Source = 'event' | 'external' | 'task' | 'project' | 'stage' | 'hook';

/** The kinds that are synchronized with an account of the person's at a provider. */
export type ConnectedKind = 'google' | 'microsoft' | 'caldav';
export type CalendarKind = 'local' | 'ics' | ConnectedKind;
export type SyncMode = 'two_way' | 'read_only';

export type CalendarRow = {
  id: string;
  name: string;
  color: string;
  kind: CalendarKind;
  /** Only connected calendars have these. */
  connection_id: string | null;
  account: string | null;
  sync_mode: SyncMode | null;
  remote_writable: boolean | null;
  pending_changes: number;
  needs_reconnect: boolean;
  is_default: boolean;
  read_only: boolean;
  mine: boolean;
  editable: boolean;
  manageable: boolean;
  events: number;
  source_host: string | null;
  refresh_minutes: number | null;
  last_sync_at: string | null;
  last_attempt_at: string | null;
  sync_error: string | null;
};

export type Item = {
  source: Source;
  id: string;
  title: string;
  all_day: boolean;
  start: string;
  end: string;
  timezone: string | null;
  recurring: boolean;
  occurrence: string;
  editable: boolean;
  mine: boolean;
  calendar_id?: string | null;
  calendar_name?: string | null;
  color?: string | null;
  location?: string | null;
  project?: string | null;
  project_name?: string | null;
  status?: string | null;
};

export type ItemList = { items: Item[]; truncated: boolean; unavailable: Source[] };

export type CalendarEvent = {
  id: string;
  calendar_id: string;
  calendar_name: string;
  title: string;
  all_day: boolean;
  start: string;
  end: string;
  timezone: string | null;
  rrule: string | null;
  description: string | null;
  location: string | null;
  reminder_minutes: number[];
  read_only: boolean;
  editable: boolean;
  /** Why an event of a two-way calendar cannot be changed here. */
  read_only_reason: string | null;
  read_only_detail: string | null;
  /** Changed here and not sent to the provider yet. */
  sync_pending: boolean;
};

export type Feed = {
  enabled: boolean;
  url: string | null;
  path: string | null;
  sources: Source[];
};

export const browserZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

/** Calendars are personal: only the caller's own are ever shown. */
export const listCalendars = () => api<{ items: CalendarRow[] }>(`${BASE}/calendars`).then((r) => r.items);
export const importCalendar = (body: { name: string; url: string; color: string; refresh_minutes: number }) =>
  api<CalendarRow>(`${BASE}/calendars/import`, { method: 'POST', json: body });
export const updateCalendar = (id: string, patch: { name?: string; color?: string; refresh_minutes?: number; sync_mode?: SyncMode; discard_pending?: boolean }) =>
  api<CalendarRow>(`${BASE}/calendars/${enc(id)}`, { method: 'PATCH', json: patch });
export const deleteCalendar = (id: string) => api<unknown>(`${BASE}/calendars/${enc(id)}`, { method: 'DELETE' });
export const syncCalendar = (id: string) => api<CalendarRow>(`${BASE}/calendars/${enc(id)}/sync`, { method: 'POST' });

/** Tasks, dates and schedules are everything the account reaches, so `mine` stays off. */
export function listItems(range: { start: string; end: string }, sources: Source[], timezone = browserZone()): Promise<ItemList> {
  const query = new URLSearchParams({ start: range.start, end: range.end, timezone, mine: 'false' });
  for (const source of sources) query.append('sources', source);
  return api<ItemList>(`${BASE}/items?${query}`);
}

/** Events of a calendar that is not the person's own are left out; the other sources are not theirs to own. */
export const ownItems = (items: Item[], calendars: Pick<CalendarRow, 'id'>[]): Item[] => {
  const own = new Set(calendars.map((c) => c.id));
  return items.filter((item) => (item.source !== 'event' && item.source !== 'external') || own.has(item.calendar_id ?? ''));
};

export const getEvent = (id: string) => api<CalendarEvent>(`${BASE}/events/${enc(id)}`);
export const createEvent = (body: Record<string, unknown>) => api<CalendarEvent>(`${BASE}/events`, { method: 'POST', json: body });
export const updateEvent = (id: string, patch: Record<string, unknown>) => api<CalendarEvent>(`${BASE}/events/${enc(id)}`, { method: 'PATCH', json: patch });
export const deleteEvent = (id: string) => api<unknown>(`${BASE}/events/${enc(id)}`, { method: 'DELETE' });

export const getFeed = () => api<Feed>(`${BASE}/feed`);
export const putFeed = (body: { sources?: Source[] }) => api<Feed>(`${BASE}/feed`, { method: 'PUT', json: body });
export const rotateFeed = () => api<Feed>(`${BASE}/feed/rotate`, { method: 'POST' });
export const deleteFeed = () => api<unknown>(`${BASE}/feed`, { method: 'DELETE' });

/** The link to copy: the server gives it whole when it knows its public address. */
export const feedLink = (feed: Feed, origin: string): string => feed.url ?? `${origin}${feed.path ?? ''}`;
/** The same link with its secret hidden, for the screen. */
export const maskedLink = (link: string): string => link.replace(/\/feed\/[^/]+\.ics$/, '/feed/••••••••••••.ics');

// --------------------------------------------------------------------------- days

const DAY_MS = 86_400_000;
const pad = (n: number) => String(n).padStart(2, '0');

const toUtc = (day: string): number => {
  const [y, m, d] = day.split('-').map(Number);
  return Date.UTC(y!, m! - 1, d!);
};
const fromUtc = (ms: number): string => new Date(ms).toISOString().slice(0, 10);

export const isDay = (value: string | null | undefined): value is string =>
  !!value && /^\d{4}-\d{2}-\d{2}$/.test(value) && fromUtc(toUtc(value)) === value;
export const addDays = (day: string, n: number): string => fromUtc(toUtc(day) + n * DAY_MS);
export const diffDays = (from: string, to: string): number => Math.round((toUtc(to) - toUtc(from)) / DAY_MS);
/** The first day of the day's week; `first` is 1 for weeks from Monday, 0 from Sunday. */
export const weekStart = (day: string, first: 0 | 1 = 1): string => addDays(day, -((new Date(toUtc(day)).getUTCDay() + 7 - first) % 7));
export const monthStart = (day: string): string => `${day.slice(0, 7)}-01`;

/** The first day of the month `n` months away. */
export function addMonths(day: string, n: number): string {
  const [y, m] = day.split('-').map(Number);
  return fromUtc(Date.UTC(y!, m! - 1 + n, 1));
}

export type View = 'month' | 'week' | 'day';

/** The days on view: whole weeks, or the one day. */
export function viewDays(view: View, date: string, firstDay: 0 | 1 = 1): string[] {
  if (view === 'day') return [date];
  const first = weekStart(view === 'month' ? monthStart(date) : date, firstDay);
  const count = view === 'week' ? 7 : (Math.floor(diffDays(first, addDays(addMonths(date, 1), -1)) / 7) + 1) * 7;
  return Array.from({ length: count }, (_, i) => addDays(first, i));
}

export const shiftDate = (view: View, date: string, step: -1 | 1): string => (view === 'month' ? addMonths(date, step) : addDays(date, view === 'day' ? step : step * 7));

const utcDate = (day: string) => new Date(toUtc(day));
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export function rangeTitle(view: View, date: string, lang: string, firstDay: 0 | 1 = 1): string {
  if (view === 'month') {
    const month = new Intl.DateTimeFormat(lang, { month: 'long', timeZone: 'UTC' }).format(utcDate(date));
    return `${capital(month)} ${date.slice(0, 4)}`;
  }
  if (view === 'day') {
    const options = { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' } as const;
    return capital(new Intl.DateTimeFormat(lang, options).format(utcDate(date)));
  }
  const first = weekStart(date, firstDay);
  return new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).formatRange(utcDate(first), utcDate(addDays(first, 6)));
}

export const weekdayShort = (day: string, lang: string): string =>
  capital(new Intl.DateTimeFormat(lang, { weekday: 'short', timeZone: 'UTC' }).format(utcDate(day)).replace('.', ''));

export const longDay = (day: string, lang: string): string =>
  capital(new Intl.DateTimeFormat(lang, { weekday: 'long', day: 'numeric', month: 'short', timeZone: 'UTC' }).format(utcDate(day)));

export const minutesOf = (iso: string): number => Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16));
export const clock = (minutes: number): string => `${pad(Math.floor(minutes / 60) % 24)}:${pad(minutes % 60)}`;

// --------------------------------------------------------------------------- entries of a day

/** One thing shown on one day: an item's part of that day, or all the runs of a schedule on it. */
export type Entry = {
  key: string;
  day: string;
  item: Item;
  /** It takes the whole day here: all-day items, and the middle days of a long one. */
  allDay: boolean;
  startMin: number;
  endMin: number;
  /** It began on this day. */
  starts: boolean;
  /** Start times of a schedule's runs on the day; only for schedules. */
  times?: string[];
};

/** What the colour list switches on and off. */
export const visibilityKey = (item: Item): string => {
  if (item.source === 'event' || item.source === 'external') return `cal:${item.calendar_id}`;
  return item.source === 'stage' ? 'project' : item.source;
};

export const itemKey = (item: Item): string => `${item.source}:${item.id}:${item.occurrence}`;

/** The entries of each day on view, in the order they are listed. */
export function entriesByDay(items: Item[], days: string[]): Map<string, Entry[]> {
  const found = new Map<string, Entry[]>(days.map((day) => [day, []]));
  const first = days[0]!;
  const last = days[days.length - 1]!;
  const runs = new Map<string, Entry>();
  for (const item of items) {
    const startDay = item.start.slice(0, 10);
    let endDay = item.end.slice(0, 10);
    const from = item.all_day ? 0 : minutesOf(item.start);
    let to = item.all_day ? 1440 : minutesOf(item.end);
    // Ending at midnight does not reach into the next day.
    if (!item.all_day && to === 0 && endDay > startDay) {
      endDay = addDays(endDay, -1);
      to = 1440;
    }
    if (item.source === 'hook') {
      const list = found.get(startDay);
      if (!list) continue;
      const key = `hook:${item.id}:${startDay}`;
      let group = runs.get(key);
      if (!group) {
        group = { key, day: startDay, item, allDay: false, startMin: from, endMin: from, starts: true, times: [] };
        runs.set(key, group);
        list.push(group);
      }
      group.times!.push(clock(from));
      group.startMin = group.endMin = Math.min(group.startMin, from);
      continue;
    }
    for (let day = startDay < first ? first : startDay; day <= endDay && day <= last; day = addDays(day, 1)) {
      const startMin = day === startDay ? from : 0;
      const endMin = day === endDay ? to : 1440;
      found.get(day)?.push({
        key: itemKey(item),
        day,
        item,
        allDay: item.all_day || (startMin === 0 && endMin === 1440),
        startMin,
        endMin,
        starts: day === startDay,
      });
    }
  }
  for (const group of runs.values()) group.times!.sort();
  for (const list of found.values()) {
    list.sort((a, b) => Number(!a.allDay) - Number(!b.allDay) || a.startMin - b.startMin || a.item.title.localeCompare(b.item.title));
  }
  return found;
}

/** Several runs of a schedule are one entry that has no single time. */
export const isGroup = (entry: Entry): boolean => (entry.times?.length ?? 0) > 1;

export type Placed = { entry: Entry; column: number; columns: number };

/** The shortest block drawn in the week grid, in minutes. */
export const MIN_BLOCK = 30;

/** Side by side columns for the timed entries of a day that overlap. */
export function placeDay(entries: Entry[]): Placed[] {
  const timed = entries.filter((e) => !e.allDay && !isGroup(e)).sort((a, b) => a.startMin - b.startMin || b.endMin - a.endMin);
  const placed: Placed[] = [];
  let cluster: Placed[] = [];
  let ends: number[] = [];
  let clusterEnd = -1;
  const flush = () => {
    for (const p of cluster) p.columns = ends.length;
    cluster = [];
    ends = [];
  };
  for (const entry of timed) {
    if (entry.startMin >= clusterEnd) flush();
    const end = Math.max(entry.endMin, entry.startMin + MIN_BLOCK);
    let column = ends.findIndex((free) => free <= entry.startMin);
    if (column < 0) column = ends.push(end) - 1;
    else ends[column] = end;
    clusterEnd = Math.max(clusterEnd, end);
    const item = { entry, column, columns: 1 };
    cluster.push(item);
    placed.push(item);
  }
  flush();
  return placed;
}

// --------------------------------------------------------------------------- runs of schedules

const PARALLEL = 6;

/**
 * The runs of schedules in a range. The server gives at most a hundred per schedule and request, so a
 * frequent one is asked for again day by day, only from yesterday on (there are no past runs).
 * `capped` are the days that still have more than what is listed.
 */
export async function loadRuns(
  days: string[],
  today: string,
  fetchRange: (range: { start: string; end: string }) => Promise<ItemList>,
): Promise<{ items: Item[]; capped: Set<string>; unavailable: boolean }> {
  const whole = await fetchRange({ start: days[0]!, end: days[days.length - 1]! });
  const unavailable = whole.unavailable.includes('hook');
  const capped = new Set<string>();
  if (!whole.truncated) return { items: whole.items, capped, unavailable };
  const from = addDays(today, -1);
  const wanted = days.filter((day) => day >= from);
  const items: Item[] = [];
  let next = 0;
  const worker = async () => {
    while (next < wanted.length) {
      const day = wanted[next++]!;
      const found = await fetchRange({ start: day, end: day });
      items.push(...found.items);
      if (found.truncated) capped.add(day);
    }
  };
  await Promise.all(Array.from({ length: Math.min(PARALLEL, wanted.length) }, worker));
  return { items, capped, unavailable };
}

// --------------------------------------------------------------------------- what is shown

/** Schedules are many: off until asked for. */
export const DEFAULT_HIDDEN = ['hook'];

export function parseHidden(raw: string | null): string[] {
  try {
    const value: unknown = JSON.parse(raw ?? 'null');
    if (Array.isArray(value)) return value.filter((x): x is string => typeof x === 'string');
  } catch {
    /* a corrupt value is the default */
  }
  return DEFAULT_HIDDEN;
}

export const toggleHidden = (hidden: string[], key: string): string[] => (hidden.includes(key) ? hidden.filter((k) => k !== key) : [...hidden, key]);

/** The stored English name of the default calendar, shown in the person's language. */
export const isUntouchedDefault = (calendar: Pick<CalendarRow, 'is_default' | 'name'>): boolean => calendar.is_default && calendar.name === 'My events';

// --------------------------------------------------------------------------- repetition

export const FREQUENCIES = ['daily', 'weekly', 'monthly', 'yearly'] as const;
export type Frequency = (typeof FREQUENCIES)[number];
export type Repeat = 'none' | Frequency | 'custom';
export type Ends = 'never' | 'until' | 'count';
export const WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'] as const;

export type Repetition = { repeat: Repeat; interval: string; weekdays: string[]; ends: Ends; until: string; count: string; rule: string };

export const NO_REPETITION: Repetition = { repeat: 'none', interval: '1', weekdays: [], ends: 'never', until: '', count: '10', rule: '' };

/** The day a stored `UNTIL` falls on for the event's zone. */
function untilDay(value: string, zone: string): string {
  const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?$/.exec(value);
  if (!m) return '';
  const [, y, mo, d, h, mi, s, utc] = m;
  if (!utc) return `${y}-${mo}-${d}`;
  const moment = new Date(Date.UTC(Number(y), Number(mo) - 1, Number(d), Number(h), Number(mi), Number(s)));
  return new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(moment);
}

/** A rule as the form's choices; what they cannot say stays as text (`custom`). */
export function parseRepetition(rrule: string | null, zone: string): Repetition {
  if (!rrule) return NO_REPETITION;
  const custom: Repetition = { ...NO_REPETITION, repeat: 'custom', rule: rrule };
  const parts = new Map(rrule.replace(/^RRULE:/i, '').split(';').filter(Boolean).map((p) => p.split('=') as [string, string]));
  const freq = FREQUENCIES.find((f) => f.toUpperCase() === parts.get('FREQ'));
  if (!freq) return custom;
  for (const name of parts.keys()) if (!['FREQ', 'INTERVAL', 'BYDAY', 'UNTIL', 'COUNT', 'WKST'].includes(name)) return custom;
  const weekdays = parts.get('BYDAY')?.split(',') ?? [];
  if (weekdays.length && (freq !== 'weekly' || weekdays.some((d) => !(WEEKDAYS as readonly string[]).includes(d)))) return custom;
  const until = parts.has('UNTIL') ? untilDay(parts.get('UNTIL')!, zone) : '';
  return {
    repeat: freq,
    interval: parts.get('INTERVAL') ?? '1',
    weekdays: WEEKDAYS.filter((d) => weekdays.includes(d)),
    ends: parts.has('COUNT') ? 'count' : until ? 'until' : 'never',
    until,
    count: parts.get('COUNT') ?? '10',
    rule: rrule,
  };
}

export function buildRule(r: Repetition): string | null {
  if (r.repeat === 'none') return null;
  if (r.repeat === 'custom') return r.rule.trim() || null;
  const parts = [`FREQ=${r.repeat.toUpperCase()}`];
  if (Number(r.interval) > 1) parts.push(`INTERVAL=${Number(r.interval)}`);
  if (r.repeat === 'weekly' && r.weekdays.length) parts.push(`BYDAY=${WEEKDAYS.filter((d) => r.weekdays.includes(d)).join(',')}`);
  if (r.ends === 'count') parts.push(`COUNT=${Number(r.count)}`);
  if (r.ends === 'until' && r.until) parts.push(`UNTIL=${r.until.replaceAll('-', '')}`);
  return parts.join(';');
}

// --------------------------------------------------------------------------- the event form

export const REMINDER_CHOICES = [0, 5, 10, 15, 30, 60, 120, 1440, 2880, 10080];
export const MAX_REMINDERS = 5;

export type EventForm = Repetition & {
  calendarId: string;
  title: string;
  allDay: boolean;
  startDate: string;
  startTime: string;
  endDate: string;
  endTime: string;
  timezone: string;
  location: string;
  description: string;
  reminders: number[];
};

export function newEventForm(day: string, calendarId: string, timezone = browserZone()): EventForm {
  return {
    ...NO_REPETITION,
    calendarId,
    title: '',
    allDay: false,
    startDate: day,
    startTime: '09:00',
    endDate: day,
    endTime: '10:00',
    timezone,
    location: '',
    description: '',
    reminders: [],
  };
}

/** The server writes a saved event's times in the event's own zone: its wall clock is what is edited. */
export function formFromEvent(event: CalendarEvent, timezone = browserZone()): EventForm {
  const zone = event.timezone ?? timezone;
  return {
    ...parseRepetition(event.rrule, zone),
    calendarId: event.calendar_id,
    title: event.title,
    allDay: event.all_day,
    startDate: event.start.slice(0, 10),
    startTime: event.all_day ? '09:00' : event.start.slice(11, 16),
    endDate: event.end.slice(0, 10),
    endTime: event.all_day ? '10:00' : event.end.slice(11, 16),
    timezone: zone,
    location: event.location ?? '',
    description: event.description ?? '',
    reminders: event.reminder_minutes,
  };
}

const stamp = (day: string, time: string) => toUtc(day) / 60000 + minutesOf(`${day}T${time}`);
const unstamp = (minutes: number) => {
  const iso = new Date(minutes * 60000).toISOString();
  return [iso.slice(0, 10), iso.slice(11, 16)] as const;
};

/** Moving the start keeps the length. */
export function moveStart(form: EventForm, startDate: string, startTime: string): Partial<EventForm> {
  if (!startDate || !startTime) return { startDate, startTime };
  if (form.allDay) return { startDate, startTime, endDate: addDays(startDate, Math.max(0, diffDays(form.startDate, form.endDate))) };
  if (!form.startTime || !form.endTime) return { startDate, startTime };
  const length = Math.max(0, stamp(form.endDate, form.endTime) - stamp(form.startDate, form.startTime));
  const [endDate, endTime] = unstamp(stamp(startDate, startTime) + length);
  return { startDate, startTime, endDate, endTime };
}

export type FormProblem = 'title' | 'time' | 'order' | 'repeat' | 'calendar';

/** Times picked on the grid are rounded to this. */
export const SNAP_MIN = 15;

/** A stretch picked on the grid: whole days, or a part of one. */
export type Picked = Pick<EventForm, 'allDay' | 'startDate' | 'startTime' | 'endDate' | 'endTime'>;

/** The part of a day between two points of it, in minutes, whichever way it was dragged. */
export function pickedTimes(day: string, from: number, to: number): Picked {
  const start = Math.max(0, Math.min(from, to, 1440 - SNAP_MIN));
  const end = Math.min(1440, Math.max(from, to, start + SNAP_MIN));
  return { allDay: false, startDate: day, startTime: clock(start), endDate: end === 1440 ? addDays(day, 1) : day, endTime: clock(end) };
}

/** One hour from where it was clicked. */
export const pickedHour = (day: string, from: number): Picked => pickedTimes(day, Math.min(from, 1380), Math.min(from, 1380) + 60);

export function pickedDays(from: string, to: string): Picked {
  const [startDate, endDate] = from <= to ? [from, to] : [to, from];
  return { allDay: true, startDate, startTime: '09:00', endDate, endTime: '10:00' };
}

/** The minutes of `day` a timed form takes, or nothing when it takes none of it. */
export function formSpan(form: EventForm, day: string): { startMin: number; endMin: number } | null {
  if (form.allDay || !form.startDate || !form.endDate || !form.startTime || !form.endTime) return null;
  const startMin = form.startDate === day ? minutesOf(`${day}T${form.startTime}`) : 0;
  const endMin = form.endDate === day ? minutesOf(`${day}T${form.endTime}`) : 1440;
  if (day < form.startDate || day > form.endDate || (day !== form.startDate && endMin === 0) || endMin < startMin) return null;
  return { startMin, endMin };
}

/** Something was written in a new event: times picked on the grid alone are not worth asking about. */
export const isWritten = (form: EventForm) => !!(form.title || form.location || form.description || form.reminders.length || form.repeat !== 'none');

export function eventProblem(form: EventForm): FormProblem | null {
  if (!form.calendarId) return 'calendar';
  if (!form.title.trim()) return 'title';
  if (!form.startDate || !form.endDate || (!form.allDay && (!form.startTime || !form.endTime))) return 'time';
  if (form.allDay ? form.endDate < form.startDate : stamp(form.endDate, form.endTime) < stamp(form.startDate, form.startTime)) return 'order';
  if (form.repeat !== 'none' && form.repeat !== 'custom') {
    const whole = (text: string, max: number) => /^\d+$/.test(text) && Number(text) >= 1 && Number(text) <= max;
    if (!whole(form.interval, 999)) return 'repeat';
    if (form.ends === 'count' && !whole(form.count, 5000)) return 'repeat';
    if (form.ends === 'until' && (!form.until || form.until < form.startDate)) return 'repeat';
  }
  if (form.repeat === 'custom' && !form.rule.trim()) return 'repeat';
  return null;
}

const moment = (form: EventForm) => ({
  all_day: form.allDay,
  start: form.allDay ? form.startDate : `${form.startDate}T${form.startTime}`,
  end: form.allDay ? form.endDate : `${form.endDate}T${form.endTime}`,
  timezone: form.timezone,
});

export function createBody(form: EventForm): Record<string, unknown> {
  return {
    calendar_id: form.calendarId,
    title: form.title.trim(),
    ...moment(form),
    rrule: buildRule(form),
    description: form.description || null,
    location: form.location || null,
    reminder_minutes: form.reminders,
  };
}

/** Only what changed: a series keeps its skipped dates as long as its times and rule are not sent. */
export function updateBody(form: EventForm, initial: EventForm): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  if (form.calendarId !== initial.calendarId) body.calendar_id = form.calendarId;
  if (form.title.trim() !== initial.title) body.title = form.title.trim();
  if (JSON.stringify(moment(form)) !== JSON.stringify(moment(initial))) Object.assign(body, moment(form));
  if (buildRule(form) !== buildRule(initial)) body.rrule = buildRule(form);
  if (form.description !== initial.description) body.description = form.description;
  if (form.location !== initial.location) body.location = form.location;
  if (JSON.stringify(form.reminders) !== JSON.stringify(initial.reminders)) body.reminder_minutes = form.reminders;
  return body;
}

// --------------------------------------------------------------------------- connections

export const COLORS = ['#3b82f6', '#d97706', '#7c3aed', '#64748b', '#16a34a', '#0d9488', '#db2777', '#dc2626'];
export const REFRESH_CHOICES = [15, 30, 60, 180, 360, 720, 1440];

export const isConnected = (kind: CalendarKind | undefined): kind is ConnectedKind => kind === 'google' || kind === 'microsoft' || kind === 'caldav';

export type SyncState = 'ok' | 'error' | 'pending' | 'reauth';
export const syncState = (c: Pick<CalendarRow, 'sync_error' | 'last_sync_at'> & { needs_reconnect?: boolean }): SyncState =>
  c.needs_reconnect ? 'reauth' : c.sync_error ? 'error' : c.last_sync_at ? 'ok' : 'pending';

export function ago(iso: string, lang: string, now = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
  const format = new Intl.RelativeTimeFormat(lang, { numeric: 'auto', style: 'short' });
  const size = Math.abs(seconds);
  if (size < 60) return format.format(0, 'second');
  if (size < 3600) return format.format(Math.round(seconds / 60), 'minute');
  if (size < 86400) return format.format(Math.round(seconds / 3600), 'hour');
  return format.format(Math.round(seconds / 86400), 'day');
}
