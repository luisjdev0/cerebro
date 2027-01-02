// The timeline's API and the pure side of the screen: dates, what a drag changes, which rows show.
// Dates are `YYYY-MM-DD`; as numbers they are days since 1970, so arithmetic ignores time zones.
import { api } from './api';
import { isOverdue, today, type Progress, type ProjectStatus, type Stage, type Status } from './planner';

export type TimelineTask = {
  id: string;
  title: string;
  status: Status;
  start_date: string | null;
  due_date: string | null;
  due_time?: string | null;
  timezone?: string | null;
  owner_user_id: string | null;
  created_by: string | null;
  can_edit: boolean;
};
export type TimelineStage = Stage & { tasks: TimelineTask[] };
export type TimelineProject = {
  slug: string;
  name: string;
  status: ProjectStatus;
  target_date: string | null;
  archived_at: string | null;
  progress: Progress;
  /** Its own dates and its stages': its creator or an administrator. */
  can_edit: boolean;
  stages: TimelineStage[];
};
export type Timeline = { projects: TimelineProject[]; truncated: boolean };

export function getTimeline(project?: string): Promise<Timeline> {
  const query = new URLSearchParams({ today: today() });
  if (project) query.set('project', project);
  return api<Timeline>(`/planner/timeline?${query}`);
}

export const ZOOMS = ['weeks', 'months'] as const;
export type Zoom = (typeof ZOOMS)[number];
/** Pixels a day takes. */
export const DAY_WIDTH: Record<Zoom, number> = { weeks: 11, months: 7.6 };

// ---------------------------------------------------------------------------------- days

export const dayNumber = (iso: string) => Math.round(Date.parse(`${iso}T00:00:00Z`) / 86_400_000);
export const dayIso = (day: number) => new Date(day * 86_400_000).toISOString().slice(0, 10);

/** The Monday of the day's week. Day 0 was a Thursday. */
export const weekStart = (day: number) => day - ((((day + 3) % 7) + 7) % 7);
export const monthStart = (day: number) => dayNumber(`${dayIso(day).slice(0, 7)}-01`);
const nextMonth = (day: number) => monthStart(monthStart(day) + 32);

// ------------------------------------------------------------------------- dates and drags

/** The two dates of something that has them: a task's start and due, a stage's start and target. */
export type Dates = { start: string | null; end: string | null };
/** First and last day, both included. */
export type Span = { from: number; to: number };

/** With a single date it takes that one day. */
export function spanOf({ start, end }: Dates): Span | null {
  const from = start ?? end;
  const to = end ?? start;
  return from && to ? { from: dayNumber(from), to: dayNumber(to) } : null;
}

export type DragMode = 'move' | 'start' | 'end';

/**
 * The dates after dragging `delta` days. Moving shifts the dates there are. Dragging an end changes
 * that one, never past the other; with a single date, the day it showed stays as the other end.
 */
export function dragDates(mode: DragMode, dates: Dates, delta: number): Dates {
  const span = spanOf(dates);
  if (!span || !delta) return dates;
  if (mode === 'move') {
    const shift = (iso: string | null) => (iso ? dayIso(dayNumber(iso) + delta) : null);
    return { start: shift(dates.start), end: shift(dates.end) };
  }
  const edge = mode === 'start' ? Math.min(span.from + delta, span.to) : Math.max(span.to + delta, span.from);
  if (edge === (mode === 'start' ? span.from : span.to)) return dates;
  return mode === 'start' ? { start: dayIso(edge), end: dayIso(span.to) } : { start: dayIso(span.from), end: dayIso(edge) };
}

export const sameDates = (a: Dates, b: Dates) => a.start === b.start && a.end === b.end;

/** Which end of a bar was grabbed, by where in it; the middle moves it. */
export function dragMode(offset: number, width: number, handle: number): DragMode {
  const edge = Math.min(handle, width / 3);
  return offset <= edge ? 'start' : offset >= width - edge ? 'end' : 'move';
}

// ------------------------------------------------------------------------------- spans

export const taskDates = (task: TimelineTask): Dates => ({ start: task.start_date, end: task.due_date });
export const stageDates = (stage: TimelineStage): Dates => ({ start: stage.start_date, end: stage.target_date });

const cover = (days: number[]): Span | null => (days.length ? { from: Math.min(...days), to: Math.max(...days) } : null);
const daysOf = (...dates: (string | null)[]) => dates.filter((d): d is string => d !== null).map(dayNumber);
const taskDays = (stage: TimelineStage) => stage.tasks.flatMap((t) => daysOf(t.start_date, t.due_date));

/** Its own dates; with none, what its tasks cover (`own: false`, which cannot be dragged). */
export function stageSpan(stage: TimelineStage): (Span & { own: boolean }) | null {
  const own = spanOf(stageDates(stage));
  if (own) return { ...own, own: true };
  const derived = cover(taskDays(stage));
  return derived && { ...derived, own: false };
}

/** From the earliest date of a stage or task to the latest one or the target. */
export function projectSpan(project: TimelineProject): Span | null {
  const days = project.stages.flatMap((s) => [...daysOf(s.start_date, s.target_date), ...taskDays(s)]);
  const covered = cover(days);
  if (!covered || !project.target_date) return covered;
  return { from: covered.from, to: Math.max(covered.to, dayNumber(project.target_date)) };
}

// --------------------------------------------------------------------------------- late

export const daysLate = (date: string | null, day: string) => (date && date < day ? dayNumber(day) - dayNumber(date) : 0);
/** Days since an overdue task was due: 0 when it is not, or when its due time passed today. */
export const taskLate = (task: TimelineTask, day: string) => (isOverdue(task, day) ? daysLate(task.due_date, day) : 0);
export const stageLate = (stage: TimelineStage, day: string) => stage.state !== 'done' && daysLate(stage.target_date, day) > 0;
export function projectLate(project: TimelineProject, day: string): boolean {
  const finished = project.status === 'done' || project.status === 'cancelled' || (project.progress.total > 0 && project.progress.done === project.progress.total);
  return !finished && daysLate(project.target_date, day) > 0;
}

// ------------------------------------------------------------------------------- filters

export type TimelineFilters = { status: Status | ''; assignee: string };

/** A task's owner: the user, or for the tokens of no user, the name it was recorded under. */
export const assigneeKey = (task: TimelineTask) => task.owner_user_id ?? task.created_by ?? '';

export function assignees(projects: TimelineProject[]): { key: string; name: string }[] {
  const found = new Map<string, string>();
  for (const p of projects) for (const s of p.stages) for (const t of s.tasks) if (assigneeKey(t)) found.set(assigneeKey(t), t.created_by ?? '—');
  return [...found].map(([key, name]) => ({ key, name })).sort((a, b) => a.name.localeCompare(b.name));
}

export const matches = (task: TimelineTask, filters: TimelineFilters) =>
  (!filters.status || task.status === filters.status) && (!filters.assignee || assigneeKey(task) === filters.assignee);

// --------------------------------------------------------------------------------- rows

export type Row =
  | { kind: 'project'; key: string; project: TimelineProject; open: boolean }
  | { kind: 'stage'; key: string; project: TimelineProject; stage: TimelineStage; open: boolean }
  | { kind: 'task'; key: string; project: TimelineProject; stage: TimelineStage; task: TimelineTask }
  | { kind: 'target'; key: string; project: TimelineProject };

export const projectKey = (slug: string) => `project:${slug}`;
export const stageKey = (id: string) => `stage:${id}`;

/** What is open before anything is toggled: the first project, or the stages still to be done. */
export function defaultExpanded(projects: TimelineProject[], single: boolean): string[] {
  if (!single) return projects[0] ? [projectKey(projects[0].slug)] : [];
  return projects.flatMap((p) => p.stages.filter((s) => s.state !== 'done').map((s) => stageKey(s.id)));
}

/**
 * All projects: a row each, with their stages when open. One project: its stages, their tasks when
 * open, and its target. Filters only say which rows show; bars keep describing the whole.
 */
export function buildRows(projects: TimelineProject[], { single, expanded, filters }: { single: boolean; expanded: string[]; filters: TimelineFilters }): Row[] {
  const filtering = !!(filters.status || filters.assignee);
  const open = new Set(expanded);
  const rows: Row[] = [];
  for (const project of projects) {
    const stages = project.stages
      .map((stage) => ({ stage, tasks: filtering ? stage.tasks.filter((t) => matches(t, filters)) : stage.tasks }))
      .filter((s) => !filtering || s.tasks.length);
    if (!single) {
      if (filtering && !stages.length) continue;
      const isOpen = open.has(projectKey(project.slug));
      rows.push({ kind: 'project', key: projectKey(project.slug), project, open: isOpen });
      if (isOpen) for (const { stage } of stages) rows.push({ kind: 'stage', key: stageKey(stage.id), project, stage, open: false });
      continue;
    }
    for (const { stage, tasks } of stages) {
      const isOpen = open.has(stageKey(stage.id));
      rows.push({ kind: 'stage', key: stageKey(stage.id), project, stage, open: isOpen });
      if (isOpen) for (const task of tasks) rows.push({ kind: 'task', key: `task:${task.id}`, project, stage, task });
    }
    rows.push({ kind: 'target', key: `target:${project.slug}`, project });
  }
  return rows;
}

// --------------------------------------------------------------------------- the axis

/** Dates this far from today are left off the axis: a mistyped year must not draw centuries. */
const REACH = 3653;

/**
 * The days the chart shows: every date and today, from the start of the first one's week or month to
 * some room after the last one, and at least `atLeast` of them.
 */
export function chartRange(projects: TimelineProject[], day: string, zoom: Zoom, atLeast: number): { from: number; days: number } {
  const now = dayNumber(day);
  const dates = projects.flatMap((p) => [...daysOf(p.target_date), ...p.stages.flatMap((s) => [...daysOf(s.start_date, s.target_date), ...taskDays(s)])]);
  const near = [...dates.filter((d) => Math.abs(d - now) <= REACH), now];
  const first = Math.min(...near);
  const from = zoom === 'weeks' ? weekStart(first) : monthStart(first);
  return { from, days: Math.max(atLeast, Math.max(...near) + 28 - from) };
}

export function monthTicks(from: number, days: number): number[] {
  const ticks = [];
  for (let day = monthStart(from); day < from + days; day = nextMonth(day)) ticks.push(day);
  return ticks;
}

export function weekTicks(from: number, days: number): number[] {
  const ticks = [];
  for (let day = weekStart(from); day < from + days; day += 7) ticks.push(day);
  return ticks;
}

// ------------------------------------------------------------------------------ changes

export type DateTarget = { kind: 'task' | 'stage' | 'project'; project: string; id: string };

export function datesOf(projects: TimelineProject[], target: DateTarget): Dates | null {
  const project = projects.find((p) => p.slug === target.project);
  if (!project) return null;
  if (target.kind === 'project') return { start: null, end: project.target_date };
  for (const stage of project.stages) {
    if (target.kind === 'stage' && stage.id === target.id) return stageDates(stage);
    const task = target.kind === 'task' ? stage.tasks.find((t) => t.id === target.id) : undefined;
    if (task) return taskDates(task);
  }
  return null;
}

/** The timeline as it will be once the change is saved, to show it without waiting. */
export function applyDates(projects: TimelineProject[], target: DateTarget, { start, end }: Dates): TimelineProject[] {
  return projects.map((p) => {
    if (p.slug !== target.project) return p;
    if (target.kind === 'project') return { ...p, target_date: end };
    return {
      ...p,
      stages: p.stages.map((s) => {
        if (target.kind === 'stage') return s.id === target.id ? { ...s, start_date: start, target_date: end } : s;
        return { ...s, tasks: s.tasks.map((t) => (t.id === target.id ? { ...t, start_date: start, due_date: end } : t)) };
      }),
    };
  });
}

/** Only the dates that changed, under the API's names. */
export function datesPatch(kind: DateTarget['kind'], before: Dates, after: Dates): Record<string, string | null> {
  const patch: Record<string, string | null> = {};
  if (kind !== 'project' && before.start !== after.start) patch.start_date = after.start;
  if (before.end !== after.end) patch[kind === 'task' ? 'due_date' : 'target_date'] = after.end;
  return patch;
}
