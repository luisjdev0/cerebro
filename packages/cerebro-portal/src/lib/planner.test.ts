import { describe, expect, it } from 'vitest';
import { applyMove, isOverdue, projectUrl, shortDay, taskPatch, taskWhen, today, zonedInstant, type Column, type TaskInput, type TaskSummary } from './planner';

const task = (id: string, status: TaskSummary['status']): TaskSummary => ({
  id, status, title: id, excerpt: null, blocked_reason: status === 'blocked' ? 'why' : null, start_date: null, due_date: null, position: 0,
  project: { slug: 'p', name: 'P' }, stage: { id: 's', name: 'S' },
});
const columns: Column[] = [
  { status: 'pending', total: 2, tasks: [task('a', 'pending'), task('b', 'pending')] },
  { status: 'blocked', total: 1, tasks: [task('c', 'blocked')] },
];
const ids = (c: Column[]) => c.map((x) => [x.total, x.tasks.map((t) => t.id).join('')]);

describe('applyMove', () => {
  it('moves above a task or to the end, keeping the totals', () => {
    expect(ids(applyMove(columns, 'b', 'pending', 'a'))).toEqual([[2, 'ba'], [1, 'c']]);
    expect(ids(applyMove(columns, 'a', 'blocked', null))).toEqual([[1, 'b'], [2, 'ca']]);
  });
  it('drops the reason of what leaves Blocked and ignores unknown tasks', () => {
    expect(applyMove(columns, 'c', 'pending', null)[0]!.tasks[2]!.blocked_reason).toBeNull();
    expect(applyMove(columns, 'x', 'pending', null)).toBe(columns);
  });
});

describe('dates', () => {
  it('uses the local day', () => expect(today(new Date(2027, 0, 5, 23, 59))).toBe('2027-01-05'));
  it('marks as overdue only what is past and not done', () => {
    expect(isOverdue({ status: 'pending', due_date: '2027-01-04' }, '2027-01-05')).toBe(true);
    expect(isOverdue({ status: 'pending', due_date: '2027-01-05' }, '2027-01-05')).toBe(false);
    expect(isOverdue({ status: 'done', due_date: '2027-01-01' }, '2027-01-05')).toBe(false);
  });
  it('names the near days and shortens the rest', () => {
    expect(shortDay('2027-01-04', 'en', '2027-01-05')).toBe('yesterday');
    expect(shortDay('2027-01-05', 'es', '2027-01-05')).toBe('hoy');
    expect(shortDay('2027-01-28', 'en', '2027-01-05')).toBe('Jan 28');
    expect(shortDay('2026-12-30', 'en', '2027-01-05')).toBe('Dec 30, 2026');
  });
});

describe('task times', () => {
  const bogota = 'America/Bogota';
  it('turns a wall clock of a zone into an instant, across a clock change too', () => {
    expect(new Date(zonedInstant('2027-03-10', '23:00', bogota)!).toISOString()).toBe('2027-03-11T04:00:00.000Z');
    expect(new Date(zonedInstant('2027-03-28', '12:00', 'Europe/Madrid')!).toISOString()).toBe('2027-03-28T10:00:00.000Z');
    expect(zonedInstant('2027-03-10', '10:00', 'No/Where')).toBeNull();
  });
  it('shows a time in the zone asked for, on the day it falls there, and leaves plain dates alone', () => {
    const t = { start_date: '2027-03-10', start_time: null, due_date: '2027-03-10', due_time: '23:00', timezone: bogota };
    expect(taskWhen(t, 'due', 'Europe/Madrid')).toEqual({ date: '2027-03-11', time: '05:00' });
    expect(taskWhen(t, 'start', 'Europe/Madrid')).toEqual({ date: '2027-03-10', time: '' });
  });
  it('is overdue once the moment has passed', () => {
    const t = { status: 'pending' as const, due_date: '2027-03-10', due_time: '23:00', timezone: bogota };
    const due = Date.parse('2027-03-11T04:00:00Z');
    expect(isOverdue(t, '2027-03-11', due - 60_000)).toBe(false);
    expect(isOverdue(t, '2027-03-10', due + 60_000)).toBe(true);
    expect(isOverdue({ ...t, status: 'done' }, '2027-03-12', due + 60_000)).toBe(false);
  });
});

describe('taskPatch', () => {
  const before: TaskInput = { title: 't', description: null, stage: 's', status: 'blocked', blocked_reason: 'why', start_date: null, due_date: '2027-01-01', start_time: null, due_time: null, timezone: null };
  it('sends only what changed, and nothing when nothing did', () => {
    expect(taskPatch(before, before)).toEqual({});
    expect(taskPatch(before, { ...before, due_date: null, title: 'u' })).toEqual({ title: 'u', due_date: null });
  });
  it('sends a timed task\'s dates, times and zone together, and only when they changed', () => {
    const timed: TaskInput = { ...before, start_date: '2027-01-01', due_time: '10:00', timezone: 'Europe/Madrid' };
    expect(taskPatch(timed, { ...timed, title: 'u' })).toEqual({ title: 'u' });
    expect(taskPatch(timed, { ...timed, start_time: '09:00' })).toEqual({
      start_date: '2027-01-01', start_time: '09:00', due_date: '2027-01-01', due_time: '10:00', timezone: 'Europe/Madrid',
    });
    expect(taskPatch(timed, { ...timed, due_time: null, timezone: null })).toMatchObject({ due_time: null, timezone: null });
    expect(taskPatch(before, { ...before, due_date: '2027-01-02' })).toEqual({ due_date: '2027-01-02' });
  });
  it('leaves the reason to the API when the task leaves Blocked', () => {
    expect(taskPatch(before, { ...before, status: 'done' })).toEqual({ status: 'done' });
  });
});

describe('projectUrl', () => {
  it('names the project in the address', () => expect(projectUrl('a-b')).toBe('/projects?project=a-b'));
});
