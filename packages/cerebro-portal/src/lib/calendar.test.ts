import { describe, expect, it } from 'vitest';
import {
  addDays,
  addMonths,
  ago,
  buildRule,
  createBody,
  DEFAULT_HIDDEN,
  entriesByDay,
  eventProblem,
  formFromEvent,
  isDay,
  loadRuns,
  maskedLink,
  moveStart,
  newEventForm,
  ownItems,
  parseHidden,
  parseRepetition,
  placeDay,
  rangeTitle,
  formSpan,
  isWritten,
  pickedDays,
  pickedHour,
  pickedTimes,
  shiftDate,
  updateBody,
  viewDays,
  visibilityKey,
  weekStart,
  type CalendarEvent,
  type Item,
  type ItemList,
  type Source,
} from './calendar';

const item = (patch: Partial<Item> & { start: string }): Item => ({
  source: 'event' as Source,
  id: 'a',
  title: 'A',
  all_day: patch.start.length === 10,
  end: patch.start,
  timezone: null,
  recurring: false,
  occurrence: patch.start,
  editable: true,
  mine: true,
  ...patch,
});

describe('days', () => {
  it('moves across months and years', () => {
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01');
    expect(addDays('2027-03-01', -1)).toBe('2027-02-28');
    expect(addMonths('2027-01-31', 1)).toBe('2027-02-01');
    expect(addMonths('2027-01-15', -1)).toBe('2026-12-01');
    expect(isDay('2027-02-29')).toBe(false);
    expect(isDay('2028-02-29')).toBe(true);
    expect(isDay('nope')).toBe(false);
  });
  it('can start weeks on Sunday', () => {
    expect(weekStart('2027-01-03', 0)).toBe('2027-01-03');
    expect(weekStart('2027-01-09', 0)).toBe('2027-01-03');
    expect(viewDays('month', '2027-02-01', 0)[0]).toBe('2027-01-31');
  });

  it('starts weeks on Monday', () => {
    expect(weekStart('2027-01-03')).toBe('2026-12-28');
    expect(weekStart('2027-01-04')).toBe('2027-01-04');
  });
  it('shows whole weeks of a month, four to six', () => {
    const january = viewDays('month', '2027-01-20');
    expect([january[0], january.at(-1), january.length]).toEqual(['2026-12-28', '2027-01-31', 35]);
    expect(viewDays('month', '2027-02-01')).toHaveLength(28); // starts on a Monday
    expect(viewDays('month', '2027-08-10')).toHaveLength(42);
    expect(viewDays('week', '2027-01-07')).toEqual(['2027-01-04', '2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-09', '2027-01-10']);
  });
  it('shows one day in the day view', () => {
    expect(viewDays('day', '2027-01-07')).toEqual(['2027-01-07']);
    expect(shiftDate('day', '2027-01-01', -1)).toBe('2026-12-31');
    expect(rangeTitle('day', '2027-01-02', 'es')).toMatch(/^Sábado, 2 de enero de 2027$/);
  });
  it('steps by month or by week', () => {
    expect(shiftDate('month', '2027-01-31', 1)).toBe('2027-02-01');
    expect(shiftDate('week', '2027-01-04', -1)).toBe('2026-12-28');
  });
  it('names the range in the language on view', () => {
    expect(rangeTitle('month', '2027-01-04', 'es')).toBe('Enero 2027');
    expect(rangeTitle('month', '2027-01-04', 'en')).toBe('January 2027');
    expect(rangeTitle('week', '2027-01-06', 'es')).toMatch(/^4.10 de enero de 2027$/);
  });
});

describe('entries of a day', () => {
  const days = viewDays('week', '2027-01-04');
  const by = (items: Item[]) => entriesByDay(items, days);

  it('covers every day of a long event, clipped to what is on view', () => {
    const map = by([item({ start: '2027-01-02', end: '2027-01-05' })]);
    expect(map.get('2027-01-04')).toHaveLength(1);
    expect(map.get('2027-01-05')).toHaveLength(1);
    expect(map.get('2027-01-06')).toHaveLength(0);
  });
  it('splits a timed event over midnight and ignores an end at midnight', () => {
    const map = by([item({ start: '2027-01-04T22:00:00-05:00', end: '2027-01-06T01:00:00-05:00' })]);
    expect(map.get('2027-01-04')![0]).toMatchObject({ startMin: 1320, endMin: 1440, allDay: false, starts: true });
    expect(map.get('2027-01-05')![0]).toMatchObject({ allDay: true, starts: false });
    expect(map.get('2027-01-06')![0]).toMatchObject({ startMin: 0, endMin: 60 });
    const late = by([item({ start: '2027-01-04T23:00:00Z', end: '2027-01-05T00:00:00Z' })]);
    expect(late.get('2027-01-05')).toHaveLength(0);
    expect(late.get('2027-01-04')![0]).toMatchObject({ endMin: 1440 });
  });
  it('lists all-day first, then by time', () => {
    const map = by([
      item({ id: 'b', start: '2027-01-04T11:00:00Z' }),
      item({ id: 'c', start: '2027-01-04T09:00:00Z' }),
      item({ id: 'd', start: '2027-01-04' }),
    ]);
    expect(map.get('2027-01-04')!.map((e) => e.item.id)).toEqual(['d', 'c', 'b']);
  });
  it('makes one entry of the runs of a schedule on a day', () => {
    const run = (at: string, id = 'h') => item({ source: 'hook', id, title: id, start: at, all_day: false });
    const map = by([run('2027-01-04T10:00:00Z'), run('2027-01-04T09:00:00Z'), run('2027-01-05T09:00:00Z'), run('2027-01-04T08:00:00Z', 'other')]);
    const monday = map.get('2027-01-04')!;
    expect(monday.map((e) => [e.item.id, e.times])).toEqual([['other', ['08:00']], ['h', ['09:00', '10:00']]]);
    expect(map.get('2027-01-05')![0]!.times).toEqual(['09:00']);
    // A group has no single time: it stays out of the hours of the week.
    expect(placeDay(monday).map((p) => p.entry.item.id)).toEqual(['other']);
  });
  it('places overlapping blocks side by side', () => {
    const at = (id: string, from: string, to: string) => item({ id, start: `2027-01-04T${from}:00Z`, end: `2027-01-04T${to}:00Z` });
    const placed = placeDay(by([at('a', '09:00', '11:00'), at('b', '10:00', '12:00'), at('c', '11:00', '11:30'), at('d', '13:00', '14:00')]).get('2027-01-04')!);
    expect(placed.map((p) => [p.entry.item.id, p.column, p.columns])).toEqual([['a', 0, 2], ['b', 1, 2], ['c', 0, 2], ['d', 0, 1]]);
  });
});

describe('what is shown', () => {
  it('keeps only own calendars, and everything reachable of the other sources', () => {
    const items = [
      item({ calendar_id: 'mine', start: '2027-01-04' }),
      item({ calendar_id: 'theirs', start: '2027-01-04', mine: false }),
      item({ source: 'task', start: '2027-01-04', mine: false }),
    ];
    expect(ownItems(items, [{ id: 'mine' }]).map((i) => [i.source, i.calendar_id])).toEqual([['event', 'mine'], ['task', undefined]]);
  });
  it('keys the checkbox of each item and hides schedules until asked', () => {
    expect(visibilityKey(item({ calendar_id: 'c', start: '2027-01-04' }))).toBe('cal:c');
    expect(visibilityKey(item({ source: 'stage', start: '2027-01-04' }))).toBe('project');
    expect(parseHidden(null)).toEqual(DEFAULT_HIDDEN);
    expect(parseHidden('nonsense')).toEqual(DEFAULT_HIDDEN);
    expect(parseHidden('[]')).toEqual([]);
  });
});

describe('runs of schedules', () => {
  const days = viewDays('week', '2027-01-04');
  const answer = (items: Item[], truncated = false): ItemList => ({ items, truncated, unavailable: [] });

  it('asks once when everything fits', async () => {
    const asked: string[] = [];
    await loadRuns(days, '2027-01-06', async (r) => (asked.push(`${r.start}/${r.end}`), answer([])));
    expect(asked).toEqual(['2027-01-04/2027-01-10']);
  });
  it('asks day by day from yesterday when the server cut the list, and marks the days still cut', async () => {
    const asked: string[] = [];
    const found = await loadRuns(days, '2027-01-06', async (r) => {
      if (r.start !== r.end) return answer([], true);
      asked.push(r.start);
      return answer([item({ source: 'hook', start: `${r.start}T09:00:00Z` })], r.start === '2027-01-07');
    });
    expect(asked.sort()).toEqual(['2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-09', '2027-01-10']);
    expect(found.items).toHaveLength(6);
    expect([...found.capped]).toEqual(['2027-01-07']);
  });
});

describe('repetition', () => {
  it('reads and writes the rules the form can say', () => {
    for (const rule of ['FREQ=DAILY', 'FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE', 'FREQ=MONTHLY;COUNT=5', 'FREQ=YEARLY;UNTIL=20281231']) {
      expect(buildRule(parseRepetition(rule, 'UTC'))).toBe(rule);
    }
    expect(buildRule(parseRepetition(null, 'UTC'))).toBeNull();
  });
  it("reads UNTIL as the day it is in the event's zone", () => {
    expect(parseRepetition('FREQ=DAILY;UNTIL=20270302T045959Z', 'America/Bogota')).toMatchObject({ ends: 'until', until: '2027-03-01' });
  });
  it('keeps as text what it cannot say', () => {
    for (const rule of ['FREQ=MONTHLY;BYDAY=-1FR', 'FREQ=MONTHLY;BYMONTHDAY=15', 'FREQ=WEEKLY;BYSETPOS=1']) {
      expect(parseRepetition(rule, 'UTC')).toMatchObject({ repeat: 'custom', rule });
      expect(buildRule(parseRepetition(rule, 'UTC'))).toBe(rule);
    }
  });
});

describe('the event form', () => {
  const event: CalendarEvent = {
    id: 'e',
    calendar_id: 'c',
    calendar_name: 'My events',
    title: 'Meeting',
    all_day: false,
    start: '2027-01-04T09:00:00-05:00',
    end: '2027-01-04T10:00:00-05:00',
    timezone: 'America/Bogota',
    rrule: 'FREQ=WEEKLY',
    description: null,
    location: null,
    reminder_minutes: [10],
    read_only: false,
    editable: true,
    read_only_reason: null,
    read_only_detail: null,
    sync_pending: false,
  };

  it("edits the wall clock of the event's zone and sends only what changed", () => {
    const form = formFromEvent(event, 'Europe/Madrid');
    expect(form).toMatchObject({ startTime: '09:00', timezone: 'America/Bogota', repeat: 'weekly' });
    expect(updateBody(form, form)).toEqual({});
    expect(updateBody({ ...form, title: 'Sync' }, form)).toEqual({ title: 'Sync' });
    expect(updateBody({ ...form, endTime: '11:00' }, form)).toEqual({ all_day: false, start: '2027-01-04T09:00', end: '2027-01-04T11:00', timezone: 'America/Bogota' });
    expect(updateBody({ ...form, repeat: 'none', location: 'Room' }, form)).toEqual({ rrule: null, location: 'Room' });
  });
  it('sends all-day events as dates, the last one included', () => {
    const form = { ...newEventForm('2027-01-04', 'c', 'UTC'), title: ' Trip ', allDay: true, endDate: '2027-01-06' };
    expect(createBody(form)).toMatchObject({ title: 'Trip', all_day: true, start: '2027-01-04', end: '2027-01-06', rrule: null });
    expect(formFromEvent({ ...event, all_day: true, start: '2027-01-04', end: '2027-01-06', timezone: null }, 'UTC')).toMatchObject({ endDate: '2027-01-06', timezone: 'UTC' });
  });
  it('keeps the length when the start moves', () => {
    const form = { ...newEventForm('2027-01-04', 'c', 'UTC'), startTime: '23:00', endDate: '2027-01-05', endTime: '01:00' };
    expect(moveStart(form, '2027-02-01', '10:00')).toEqual({ startDate: '2027-02-01', startTime: '10:00', endDate: '2027-02-01', endTime: '12:00' });
    expect(moveStart({ ...form, allDay: true }, '2027-01-10', form.startTime)).toMatchObject({ endDate: '2027-01-11' });
  });
  it('says what is missing', () => {
    const form = { ...newEventForm('2027-01-04', 'c', 'UTC'), title: 'x' };
    expect(eventProblem(form)).toBeNull();
    expect(eventProblem({ ...form, title: ' ' })).toBe('title');
    expect(eventProblem({ ...form, endTime: '08:00' })).toBe('order');
    expect(eventProblem({ ...form, endDate: '' })).toBe('time');
    expect(eventProblem({ ...form, repeat: 'daily', interval: '0' })).toBe('repeat');
    expect(eventProblem({ ...form, repeat: 'daily', ends: 'until', until: '2027-01-01' })).toBe('repeat');
    expect(eventProblem({ ...form, calendarId: '' })).toBe('calendar');
  });
});

describe('small texts', () => {
  it('hides the secret of a feed link', () => {
    expect(maskedLink('https://example.com/api/calendar/feed/AbC-123_x.ics')).toBe('https://example.com/api/calendar/feed/••••••••••••.ics');
  });
  it('says how long ago', () => {
    const now = Date.parse('2027-01-04T12:00:00Z');
    expect(ago('2027-01-04T11:58:00Z', 'en', now)).toMatch(/2 min/);
    expect(ago('2027-01-04T09:00:00Z', 'es', now)).toMatch(/3 h/);
  });
});

describe('a stretch picked on the grid', () => {
  it('reads a drag either way, and keeps the end of the day', () => {
    expect(pickedTimes('2027-01-06', 690, 600)).toMatchObject({ startDate: '2027-01-06', startTime: '10:00', endDate: '2027-01-06', endTime: '11:30', allDay: false });
    expect(pickedTimes('2027-01-06', 1380, 1440)).toMatchObject({ startTime: '23:00', endDate: '2027-01-07', endTime: '00:00' });
    expect(pickedHour('2027-01-06', 1425)).toMatchObject({ startTime: '23:00', endDate: '2027-01-07' });
    expect(pickedDays('2027-01-08', '2027-01-06')).toMatchObject({ allDay: true, startDate: '2027-01-06', endDate: '2027-01-08' });
  });
  it('places the new event on each day it takes', () => {
    const form = { ...newEventForm('2027-01-06', 'c'), ...pickedTimes('2027-01-06', 1380, 1440) };
    expect(formSpan(form, '2027-01-06')).toEqual({ startMin: 1380, endMin: 1440 });
    expect(formSpan(form, '2027-01-07')).toBeNull();
    expect(formSpan({ ...form, endTime: '02:00' }, '2027-01-07')).toEqual({ startMin: 0, endMin: 120 });
    expect(formSpan({ ...form, allDay: true }, '2027-01-06')).toBeNull();
  });
  it('asks before losing only what was written', () => {
    const blank = newEventForm('2027-01-06', 'c');
    expect(isWritten({ ...blank, ...pickedHour('2027-01-06', 600) })).toBe(false);
    expect(isWritten({ ...blank, title: 'a' })).toBe(true);
  });
});

describe('a timed task', () => {
  it('is a read-only block on the hour grid', () => {
    const task = item({ source: 'task' as Source, editable: false, all_day: false, start: '2027-03-10T15:00:00+00:00', end: '2027-03-10T15:30:00+00:00' });
    const [entry] = entriesByDay([task], ['2027-03-10']).get('2027-03-10')!;
    expect(entry).toMatchObject({ allDay: false, startMin: 900, endMin: 930 });
    expect(placeDay([entry!])).toHaveLength(1);
  });
});
