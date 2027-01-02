import { describe, expect, it } from 'vitest';
import {
  applyDates,
  assignees,
  buildRows,
  chartRange,
  dayIso,
  dayNumber,
  datesOf,
  datesPatch,
  defaultExpanded,
  dragDates,
  dragMode,
  monthTicks,
  projectLate,
  projectSpan,
  spanOf,
  stageSpan,
  taskLate,
  weekStart,
  weekTicks,
  type TimelineProject,
  type TimelineStage,
  type TimelineTask,
} from './timeline';

const task = (id: string, extra: Partial<TimelineTask> = {}): TimelineTask => ({
  id, title: id, status: 'pending', start_date: null, due_date: null, owner_user_id: 'u1', created_by: 'ana', can_edit: true, ...extra,
});
const stage = (id: string, extra: Partial<TimelineStage> = {}): TimelineStage => ({
  id, name: id, position: 0, start_date: null, target_date: null, state: 'pending', progress: { done: 0, total: 0 }, tasks: [], ...extra,
});
const project = (slug: string, stages: TimelineStage[] = [], extra: Partial<TimelineProject> = {}): TimelineProject => ({
  slug, name: slug, status: 'active', target_date: null, archived_at: null, progress: { done: 0, total: 0 }, can_edit: true, stages, ...extra,
});
const none = { status: '', assignee: '' } as const;

describe('days', () => {
  it('round trips, across months, years and leap days', () => {
    expect(dayIso(dayNumber('2026-12-31') + 1)).toBe('2027-01-01');
    expect(dayIso(dayNumber('2028-02-28') + 1)).toBe('2028-02-29');
    expect(dayNumber('2027-03-29') - dayNumber('2027-03-28')).toBe(1);
  });
  it('finds the Monday of a week', () => {
    expect(dayIso(weekStart(dayNumber('2027-01-03')))).toBe('2026-12-28'); // a Sunday
    expect(dayIso(weekStart(dayNumber('2027-01-04')))).toBe('2027-01-04'); // a Monday
  });
});

describe('dragging', () => {
  const dates = { start: '2027-01-05', end: '2027-01-10' };
  it('moves both dates, or only the one there is', () => {
    expect(dragDates('move', dates, 3)).toEqual({ start: '2027-01-08', end: '2027-01-13' });
    expect(dragDates('move', { start: null, end: '2027-01-10' }, -2)).toEqual({ start: null, end: '2027-01-08' });
    expect(dragDates('move', { start: '2027-01-10', end: null }, 1)).toEqual({ start: '2027-01-11', end: null });
  });
  it('changes one end and never puts the start after the end', () => {
    expect(dragDates('start', dates, 2)).toEqual({ start: '2027-01-07', end: '2027-01-10' });
    expect(dragDates('start', dates, 20)).toEqual({ start: '2027-01-10', end: '2027-01-10' });
    expect(dragDates('end', dates, -20)).toEqual({ start: '2027-01-05', end: '2027-01-05' });
    expect(dragDates('end', dates, 1)).toEqual({ start: '2027-01-05', end: '2027-01-11' });
  });
  it('gives a single date its other end when one is pulled', () => {
    expect(dragDates('start', { start: null, end: '2027-01-10' }, -4)).toEqual({ start: '2027-01-06', end: '2027-01-10' });
    expect(dragDates('end', { start: '2027-01-10', end: null }, 4)).toEqual({ start: '2027-01-10', end: '2027-01-14' });
  });
  it('changes nothing when nothing moves', () => {
    const single = { start: null, end: '2027-01-10' };
    expect(dragDates('move', dates, 0)).toBe(dates);
    // Pushed against its own day: no date is made up.
    expect(dragDates('start', single, 5)).toBe(single);
    expect(dragDates('end', single, -5)).toBe(single);
    expect(dragDates('move', { start: null, end: null }, 5)).toEqual({ start: null, end: null });
  });
  it('tells the ends from the middle, leaving a middle in short bars', () => {
    expect([dragMode(2, 100, 8), dragMode(50, 100, 8), dragMode(97, 100, 8)]).toEqual(['start', 'move', 'end']);
    expect(dragMode(5.5, 11, 8)).toBe('move');
  });
  it('patches only what changed, with the names of each kind', () => {
    const after = { start: '2027-01-05', end: '2027-01-12' };
    expect(datesPatch('task', dates, after)).toEqual({ due_date: '2027-01-12' });
    expect(datesPatch('stage', dates, after)).toEqual({ target_date: '2027-01-12' });
    expect(datesPatch('project', { start: null, end: '2027-01-10' }, { start: null, end: '2027-01-12' })).toEqual({ target_date: '2027-01-12' });
    expect(datesPatch('task', dates, dates)).toEqual({});
  });
  it('applies to the item it names and nothing else', () => {
    const all = [project('web', [stage('s', { tasks: [task('a'), task('b')] })]), project('app')];
    const dated = { start: '2027-01-01', end: '2027-01-02' };
    const next = applyDates(all, { kind: 'task', project: 'web', id: 'b' }, dated);
    expect(datesOf(next, { kind: 'task', project: 'web', id: 'b' })).toEqual(dated);
    expect(next[0]!.stages[0]!.tasks[0]!.due_date).toBeNull();
    expect(next[1]).toBe(all[1]);
    expect(applyDates(all, { kind: 'stage', project: 'web', id: 's' }, dated)[0]!.stages[0]!.target_date).toBe('2027-01-02');
    expect(applyDates(all, { kind: 'project', project: 'app', id: 'app' }, dated)[1]!.target_date).toBe('2027-01-02');
  });
});

describe('spans', () => {
  it('takes one day with a single date', () => {
    expect(spanOf({ start: null, end: '2027-01-10' })).toEqual({ from: dayNumber('2027-01-10'), to: dayNumber('2027-01-10') });
    expect(spanOf({ start: null, end: null })).toBeNull();
  });
  it('uses the stage dates, or else its tasks, which is not its own', () => {
    const tasks = [task('a', { due_date: '2027-01-20' }), task('b', { start_date: '2027-01-03' })];
    expect(stageSpan(stage('s', { tasks }))).toEqual({ from: dayNumber('2027-01-03'), to: dayNumber('2027-01-20'), own: false });
    expect(stageSpan(stage('s', { tasks, target_date: '2027-02-01' }))).toEqual({ from: dayNumber('2027-02-01'), to: dayNumber('2027-02-01'), own: true });
    expect(stageSpan(stage('s'))).toBeNull();
  });
  it('runs a project from its earliest date to its latest or its target', () => {
    const stages = [stage('s', { start_date: '2027-01-05', target_date: '2027-01-09', tasks: [task('a', { start_date: '2027-01-02' })] })];
    expect(projectSpan(project('web', stages, { target_date: '2027-03-01' }))).toEqual({ from: dayNumber('2027-01-02'), to: dayNumber('2027-03-01') });
    expect(projectSpan(project('web', stages, { target_date: '2027-01-07' }))!.to).toBe(dayNumber('2027-01-09'));
    // Only a target: there is no bar, only its mark.
    expect(projectSpan(project('web', [], { target_date: '2027-03-01' }))).toBeNull();
  });
});

describe('late', () => {
  it('is past its date and not finished', () => {
    expect(taskLate(task('a', { due_date: '2027-01-01' }), '2027-01-03')).toBe(2);
    expect(taskLate(task('a', { due_date: '2027-01-01', status: 'done' }), '2027-01-03')).toBe(0);
    expect(projectLate(project('p', [], { target_date: '2027-01-01' }), '2027-01-03')).toBe(true);
    expect(projectLate(project('p', [], { target_date: '2027-01-01', progress: { done: 2, total: 2 } }), '2027-01-03')).toBe(false);
    expect(projectLate(project('p', [], { target_date: '2027-01-01', status: 'cancelled' }), '2027-01-03')).toBe(false);
  });
});

describe('rows', () => {
  const web = project('web', [
    stage('one', { state: 'done', tasks: [task('a', { status: 'done' })] }),
    stage('two', { tasks: [task('b', { owner_user_id: null, created_by: 'agent' })] }),
    stage('three'),
  ]);
  const keys = (rows: ReturnType<typeof buildRows>) => rows.map((r) => r.key);

  it('lists projects, with the stages of the open ones', () => {
    const all = [web, project('app')];
    expect(keys(buildRows(all, { single: false, expanded: defaultExpanded(all, false), filters: none }))).toEqual(['project:web', 'stage:one', 'stage:two', 'stage:three', 'project:app']);
    expect(keys(buildRows(all, { single: false, expanded: [], filters: none }))).toEqual(['project:web', 'project:app']);
  });
  it('lists one project by stages and tasks, with its target last', () => {
    expect(keys(buildRows([web], { single: true, expanded: defaultExpanded([web], true), filters: none }))).toEqual(['stage:one', 'stage:two', 'task:b', 'stage:three', 'target:web']);
  });
  it('drops what no task of matches a filter', () => {
    const all = [web, project('app')];
    expect(keys(buildRows(all, { single: false, expanded: ['project:web'], filters: { status: 'done', assignee: '' } }))).toEqual(['project:web', 'stage:one']);
    expect(keys(buildRows([web], { single: true, expanded: ['stage:two'], filters: { status: '', assignee: 'agent' } }))).toEqual(['stage:two', 'task:b', 'target:web']);
  });
  it('names the owners of the tasks', () => {
    expect(assignees([web])).toEqual([{ key: 'agent', name: 'agent' }, { key: 'u1', name: 'ana' }]);
  });
});

describe('the axis', () => {
  it('covers the dates and today, from a week or month start, filling the width', () => {
    const p = [project('web', [stage('s', { start_date: '2026-12-16', target_date: '2027-02-10' })])];
    const weeks = chartRange(p, '2027-01-02', 'weeks', 10);
    expect(dayIso(weeks.from)).toBe('2026-12-14');
    expect(weeks.from + weeks.days).toBeGreaterThan(dayNumber('2027-02-10'));
    expect(dayIso(chartRange(p, '2027-01-02', 'months', 10).from)).toBe('2026-12-01');
    expect(chartRange([], '2027-01-02', 'weeks', 500).days).toBe(500);
  });
  it('ignores a date far away', () => {
    expect(chartRange([project('web', [], { target_date: '9999-01-01' })], '2027-01-02', 'weeks', 10).days).toBeLessThan(100);
  });
  it('marks weeks and months', () => {
    const from = dayNumber('2026-12-07');
    expect(weekTicks(from, 15).map(dayIso)).toEqual(['2026-12-07', '2026-12-14', '2026-12-21']);
    expect(monthTicks(from, 60).map(dayIso)).toEqual(['2026-12-01', '2027-01-01', '2027-02-01']);
  });
});
